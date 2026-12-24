/* dreamlink - userspace WAN link emulator for DREAMBED.
 *
 * Joins pairs of TAP interfaces and imposes, per direction: a serialisation rate, a
 * drop-tail buffer, propagation delay, jitter (order preserving) and Gilbert-Elliott
 * loss. It needs only /dev/net/tun, so it also runs on kernels without sch_netem.
 *
 * usage: dreamlink <control-socket> <linkname>:<tapA>:<tapB> ...
 * control (unix datagram, one command per datagram, reply "ok" or an error):
 *   set  <link> <ab|ba|both> rate_mbit=.. delay_ms=.. jitter_ms=.. loss=.. burst=.. buf_ms=..
 *   down <link>          drop everything silently (a cut that the interface cannot see)
 *   up   <link>
 *   stat <link>          tx/drop counters
 * loss is the mean loss probability; burst is the mean length of a loss burst in packets.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/if.h>
#include <linux/if_tun.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/timerfd.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#define MAXL 32
#define RING 8192              /* packets in flight per direction */
#define PKT 1800

typedef struct { int64_t due; int len; unsigned char d[PKT]; } pkt_t;
typedef struct {
    int in, out;
    double rate, delay, jitter, loss, burst, buf;   /* bit/s, ns, ns, prob, pkts, ns */
    int bad;
    int64_t busy, last_due;
    pkt_t *q; unsigned head, tail;
    uint64_t tx, txb, drop_loss, drop_q, drop_down;
} dir_t;
typedef struct { char name[32]; int up; dir_t d[2]; } link_t;

static link_t L[MAXL]; static int nl;
static uint64_t rs = 88172645463325252ULL;
static double rnd(void){ rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return (rs >> 11) * (1.0 / 9007199254740992.0); }
static int64_t now(void){ struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000000LL + t.tv_nsec; }

static int tap_open(const char *n){
    int fd = open("/dev/net/tun", O_RDWR | O_NONBLOCK); if (fd < 0){ perror("tun"); exit(1); }
    struct ifreq r; memset(&r, 0, sizeof r); r.ifr_flags = IFF_TAP | IFF_NO_PI; strncpy(r.ifr_name, n, IFNAMSIZ - 1);
    if (ioctl(fd, TUNSETIFF, &r) < 0){ perror(n); exit(1); }
    return fd;
}
static void ingress(link_t *l, dir_t *d){
    unsigned char b[PKT];
    for (int k = 0; k < 64; k++){
        int n = read(d->in, b, PKT); if (n <= 0) return;
        int64_t t = now();
        if (!l->up){ d->drop_down++; continue; }
        if (d->loss > 0){                                  /* Gilbert-Elliott, loss 1 in the bad state */
            double r = 1.0 / d->burst, p = d->loss * r / (1.0 - d->loss); if (p > 1) p = 1;
            d->bad = d->bad ? (rnd() >= r) : (rnd() < p);
            if (d->bad){ d->drop_loss++; continue; }
        }
        int64_t start = d->busy > t ? d->busy : t;
        if (start - t > d->buf || d->tail - d->head >= RING){ d->drop_q++; continue; }
        d->busy = start + (int64_t)(n * 8e9 / d->rate);
        double j = d->jitter > 0 ? d->jitter * (rnd() + rnd() + rnd() - 1.5) / 1.5 : 0;
        int64_t due = d->busy + (int64_t)(d->delay + j); if (due < d->last_due) due = d->last_due;
        d->last_due = due;
        pkt_t *p = &d->q[d->tail++ % RING]; p->due = due; p->len = n; memcpy(p->d, b, n);
    }
}
static int64_t egress(int64_t t){
    int64_t nxt = INT64_MAX;
    for (int i = 0; i < nl; i++) for (int k = 0; k < 2; k++){ dir_t *d = &L[i].d[k];
        while (d->head != d->tail){ pkt_t *p = &d->q[d->head % RING];
            if (p->due > t){ if (p->due < nxt) nxt = p->due; break; }
            if (!L[i].up) d->drop_down++;
            else if (write(d->out, p->d, p->len) == p->len){ d->tx++; d->txb += p->len; }
            d->head++; } }
    return nxt;
}
static void control(int fd){
    char m[512]; struct sockaddr_un from; socklen_t fl = sizeof from;
    int n = recvfrom(fd, m, sizeof m - 1, 0, (void *)&from, &fl); if (n <= 0) return; m[n] = 0;
    char out[512] = "ok", *sv, *cmd = strtok_r(m, " \n", &sv), *nm = strtok_r(NULL, " \n", &sv); link_t *l = NULL;
    for (int i = 0; nm && i < nl; i++) if (!strcmp(L[i].name, nm)) l = &L[i];
    if (!cmd || !l) strcpy(out, "error: unknown link");
    else if (!strcmp(cmd, "down")) l->up = 0;
    else if (!strcmp(cmd, "up")) l->up = 1;
    else if (!strcmp(cmd, "stat")){ dir_t *a = &l->d[0], *b = &l->d[1];
        snprintf(out, sizeof out, "%lu %lu %lu %lu %lu %lu %lu %lu %lu %lu", a->tx, a->txb, a->drop_loss, a->drop_q, a->drop_down,
                 b->tx, b->txb, b->drop_loss, b->drop_q, b->drop_down); }
    else if (!strcmp(cmd, "set")){ char *w = strtok_r(NULL, " \n", &sv), *kv;
        while (w && (kv = strtok_r(NULL, " \n", &sv))){ char *e = strchr(kv, '='); if (!e){ strcpy(out, "error: key=value"); break; }
            *e = 0; double v = atof(e + 1);
            for (int k = 0; k < 2; k++){ if ((!strcmp(w, "ab") && k) || (!strcmp(w, "ba") && !k)) continue; dir_t *d = &l->d[k];
                if (!strcmp(kv, "rate_mbit")) d->rate = v * 1e6; else if (!strcmp(kv, "delay_ms")) d->delay = v * 1e6;
                else if (!strcmp(kv, "jitter_ms")) d->jitter = v * 1e6; else if (!strcmp(kv, "loss")) d->loss = v;
                else if (!strcmp(kv, "burst")) d->burst = v < 1 ? 1 : v; else if (!strcmp(kv, "buf_ms")) d->buf = v * 1e6;
                else strcpy(out, "error: unknown key"); } } }
    else strcpy(out, "error: unknown command");
    sendto(fd, out, strlen(out), 0, (void *)&from, fl);
}
int main(int c, char **v){
    if (c < 3){ fprintf(stderr, "usage: %s <ctl> name:tapA:tapB ...\n", v[0]); return 2; }
    signal(SIGPIPE, SIG_IGN); struct sched_param sp = { .sched_priority = 20 };
    sched_setscheduler(0, SCHED_FIFO, &sp); mlockall(MCL_CURRENT);
    rs ^= (uint64_t)now();
    int ep = epoll_create1(0), tf = timerfd_create(CLOCK_MONOTONIC, TFD_NONBLOCK), cf = socket(AF_UNIX, SOCK_DGRAM | SOCK_NONBLOCK, 0);
    struct sockaddr_un a = { .sun_family = AF_UNIX }; strncpy(a.sun_path, v[1], sizeof a.sun_path - 1); unlink(v[1]);
    if (bind(cf, (void *)&a, sizeof a) < 0){ perror("bind"); return 1; }
    struct epoll_event e = { .events = EPOLLIN }; e.data.u32 = 10000; epoll_ctl(ep, EPOLL_CTL_ADD, tf, &e); e.data.u32 = 10001; epoll_ctl(ep, EPOLL_CTL_ADD, cf, &e);
    for (int i = 2; i < c && nl < MAXL; i++, nl++){ link_t *l = &L[nl]; char ta[32], tb[32];
        if (sscanf(v[i], "%31[^:]:%31[^:]:%31s", l->name, ta, tb) != 3){ fprintf(stderr, "bad link %s\n", v[i]); return 2; }
        int fa = tap_open(ta), fb = tap_open(tb); l->up = 1;
        for (int k = 0; k < 2; k++){ dir_t *d = &l->d[k]; d->in = k ? fb : fa; d->out = k ? fa : fb; d->rate = 1e9; d->burst = 1; d->buf = 100e6;
            d->q = calloc(RING, sizeof(pkt_t)); e.data.u32 = nl * 2 + k; epoll_ctl(ep, EPOLL_CTL_ADD, d->in, &e); } }
    printf("ready\n"); fflush(stdout);
    for (;;){ struct epoll_event ev[64]; int n = epoll_wait(ep, ev, 64, -1);
        for (int i = 0; i < n; i++){ uint32_t u = ev[i].data.u32; uint64_t x;
            if (u == 10000){ if (read(tf, &x, 8) < 0){} } else if (u == 10001) control(cf); else ingress(&L[u / 2], &L[u / 2].d[u % 2]); }
        int64_t nxt = egress(now()); struct itimerspec it = {0};
        if (nxt != INT64_MAX){ it.it_value.tv_sec = nxt / 1000000000LL; it.it_value.tv_nsec = nxt % 1000000000LL; }
        timerfd_settime(tf, TFD_TIMER_ABSTIME, &it, NULL); }
}
