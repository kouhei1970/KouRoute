/* kpl - simulated-annealing placer for the small parts of a printed circuit board
 *
 * Part of KouRoute.  SPDX-License-Identifier: MIT
 *
 * Knows nothing about KiCad.  Large parts are fixed; small parts move, alone or as mirrored groups that keep
 * their symmetry in every step.  Input is written by kouroute/place.py, see read_problem().
 *
 * Usage: kpl PROBLEM FIXED_BIN POSES_OUT [--moves N] [--seed N] [--start scatter|given] [--w name=value ...]
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { int side, np, grp, pin0; double x, y, w, h, x0, y0; int rot, rot0; } Part;    /* rot in quarter turns */
typedef struct { int part, net, supply, side; double lx, ly, x, y; } Pin;                      /* part -1: fixed */
typedef struct { int kind, n, *pin, ne; int *ea, *eb; double wire; } Net;                      /* kind 0 signal, 1 supply, 2 plane */
typedef struct { int n, m[4], sx[4], sy[4], d[4]; } Group;                                      /* d: extra half turn of a member */

static int NP, NQ, NN, NG, NX, NY; static double X0, Y0, GR, CX, CY, HARD, SOFT;
static Part *P; static Pin *Q; static Net *N; static Group *G;
static int *sat[2], *sat2[2];                       /* blocked cells (hard), and the escape room in front of IC pins (soft) */
static int CGX, CGY; static double *dem, *sup; static const double CG = 1.0;
static double Wo = 60,  Ws = 4, Wx = 1.0, Wd = 1.5, Wc = 4, Wr = 0.25, Wa = 0.35, We = 2.5, WV = 0.8, PITCH = 0.25, Wq = 2, REACH = 1.6, VD = 1.2, FILL = 0.5, Wn = 4;
typedef struct { int pin, n; double goal, *x; } Near;                /* a pin that must stay close to one of n fixed points */
static Near *R; static int NR, *r0;

static unsigned long long rs = 88172645463325252ULL;
static double rnd(void) { rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return (double)(rs >> 11) / 9007199254740992.0; }
static int ri(int n) { return (int)(rnd() * n) % n; }
static void die(const char *m) { fprintf(stderr, "kpl: %s\n", m); exit(1); }
static void *xc(size_t n, size_t s) { void *p = calloc(n ? n : 1, s); if (!p) die("out of memory"); return p; }

/* ---------- poses ---------- */
static void setpose(int i, double x, double y, int r) {
  static const int C[4] = {1, 0, -1, 0}, S[4] = {0, 1, 0, -1};
  Part *p = &P[i]; p->x = x; p->y = y; p->rot = r & 3;
  for (int k = p->pin0; k < p->pin0 + p->np; k++) {          /* KiCad: y down, positive angle = counter-clockwise */
    Q[k].x = x + Q[k].lx * C[p->rot] + Q[k].ly * S[p->rot];
    Q[k].y = y + Q[k].ly * C[p->rot] - Q[k].lx * S[p->rot];
  }
}
static void setgroup(Group *g, double x, double y, int r) {  /* pose of member 0; the others follow mirrored */
  for (int k = 0; k < g->n; k++) {
    int q = r; double mx = x, my = y;
    if (g->sx[k] < 0) { mx = 2 * CX - x; q = 2 - q; }
    if (g->sy[k] < 0) { my = 2 * CY - y; q = -q; }
    setpose(g->m[k], mx, my, (q + 2 * g->d[k] + 8) & 3);
  }
}
static double hw(const Part *p) { return (p->rot & 1 ? p->h : p->w) / 2; }
static double hh(const Part *p) { return (p->rot & 1 ? p->w : p->h) / 2; }

/* ---------- cost terms that belong to parts ---------- */
static double boxsum(const int *s, double xa, double ya, double xb, double yb) {
  int i0 = (int)floor((xa - X0) / GR), i1 = (int)ceil((xb - X0) / GR), j0 = (int)floor((ya - Y0) / GR), j1 = (int)ceil((yb - Y0) / GR);
  int full = (i1 - i0) * (j1 - j0);
  if (i0 < 0) i0 = 0; if (j0 < 0) j0 = 0; if (i1 > NX) i1 = NX; if (j1 > NY) j1 = NY;
  if (i1 <= i0 || j1 <= j0) return full * GR * GR;
  int in = (i1 - i0) * (j1 - j0), w = NX + 1;
  return (full - in + s[j1 * w + i1] - s[j0 * w + i1] - s[j1 * w + i0] + s[j0 * w + i0]) * GR * GR;
}
static double ov(double d, double r) { return r > d ? r - d : 0; }
static double part_fixed(int i, double *hard) {              /* against everything that does not move */
  Part *p = &P[i]; double a = hw(p), b = hh(p);
  double h = boxsum(sat[p->side], p->x - a, p->y - b, p->x + a, p->y + b);
  *hard += h;
  return We * boxsum(sat2[p->side], p->x - a, p->y - b, p->x + a, p->y + b);
}
static double part_near(int i) {
  double c = 0;
  for (int k = r0[i]; k < r0[i + 1]; k++) {
    double m = 1e9; for (int t = 0; t < R[k].n; t++) m = fmin(m, hypot(Q[R[k].pin].x - R[k].x[2 * t], Q[R[k].pin].y - R[k].x[2 * t + 1]));
    c += ov(0, m - R[k].goal);
  }
  return c;
}
static double pair(int i, int j, double *hard) {
  Part *p = &P[i], *q = &P[j];
  if (p->side != q->side) return 0;
  double dx = fabs(p->x - q->x), dy = fabs(p->y - q->y);
  if (dx > 5 || dy > 5) return 0;
  double rx = hw(p) + hw(q), ry = hh(p) + hh(q), c = 0;
  double hx = ov(dx, rx + HARD - 1e-6), hy = ov(dy, ry + HARD - 1e-6);
  if (hx > 0 && hy > 0) *hard += hx * hy + 0.05 * (hx < hy ? hx : hy);
  double sx = ov(dx, rx + SOFT), sy = ov(dy, ry + SOFT);
  if (sx > 0 && sy > 0) c += Ws * sx * sy;
  double gx = dx - rx, gy = dy - ry, gp = gx > 0 && gy > 0 ? sqrt(gx * gx + gy * gy) : gx > gy ? gx : gy;
  if (gp < REACH) { double v = 1 - (gp > 0 ? gp : 0) / REACH; c += Wq * v * v; }        /* spread out, even gaps */
  if (dx + dy < 3.5 && (dx < 1e-4 || dy < 1e-4) && !(p->rot + q->rot & 1)) c -= Wa;
  return c;
}

/* ---------- cost terms that belong to nets ---------- */
static double dist(const Pin *a, const Pin *b) {
  double dx = fabs(a->x - b->x), dy = fabs(a->y - b->y);
  return (dx > dy ? dx + 0.4142 * dy : dy + 0.4142 * dx) + (a->side != b->side && a->side < 2 && b->side < 2 ? WV : 0);
}
static void tree(Net *n) {                                   /* Prim */
  static double *d; static int *f, *in, cap;
  if (n->n > cap) { cap = n->n * 2; d = realloc(d, cap * sizeof *d); f = realloc(f, cap * sizeof *f); in = realloc(in, cap * sizeof *in); }
  n->ne = 0; n->wire = 0;
  if (n->kind == 2 || n->n < 2) return;
  for (int i = 0; i < n->n; i++) { d[i] = 1e9; in[i] = 0; f[i] = 0; }
  int cur = 0; in[0] = 1;
  for (int k = 1; k < n->n; k++) {
    int b = -1;
    for (int i = 0; i < n->n; i++) if (!in[i]) {
      double v = dist(&Q[n->pin[cur]], &Q[n->pin[i]]);
      if (v < d[i]) { d[i] = v; f[i] = cur; }
      if (b < 0 || d[i] < d[b]) b = i;
    }
    n->ea[n->ne] = n->pin[f[b]]; n->eb[n->ne++] = n->pin[b]; n->wire += d[b]; in[b] = 1; cur = b;
  }
}
static void demand(const Net *n, double sign, double *acc) { /* spread every edge over its box; acc: change of the congestion cost */
  if (n->kind == 2) return;
  for (int e = 0; e < n->ne; e++) {
    Pin *a = &Q[n->ea[e]], *b = &Q[n->eb[e]];
    double xa = fmin(a->x, b->x) - 0.25, xb = fmax(a->x, b->x) + 0.25, ya = fmin(a->y, b->y) - 0.25, yb = fmax(a->y, b->y) + 0.25;
    double v = sign * (dist(a, b) + 0.5) * PITCH / ((xb - xa) * (yb - ya));
    int i0 = (int)((xa - X0) / CG), i1 = (int)((xb - X0) / CG), j0 = (int)((ya - Y0) / CG), j1 = (int)((yb - Y0) / CG);
    for (int j = j0 < 0 ? 0 : j0; j <= j1 && j < CGY; j++) for (int i = i0 < 0 ? 0 : i0; i <= i1 && i < CGX; i++) {
      double ox = fmin(xb, X0 + (i + 1) * CG) - fmax(xa, X0 + i * CG), oy = fmin(yb, Y0 + (j + 1) * CG) - fmax(ya, Y0 + j * CG);
      if (ox <= 0 || oy <= 0) continue;
      double *q = &dem[j * CGX + i], s = sup[j * CGX + i], u = ov(0, *q - FILL * s), w;
      *q += v * ox * oy; w = ov(0, *q - FILL * s); *acc += w * w - u * u;
    }
  }
}
static void room(int i, double sign, double *acc) {          /* a pad and its via take room on every layer */
  for (int k = P[i].pin0; k < P[i].pin0 + P[i].np; k++) if (Q[k].net >= 0) {
    double xa = Q[k].x - 0.5, xb = xa + 1, ya = Q[k].y - 0.5, yb = ya + 1;
    int i0 = (int)((xa - X0) / CG), i1 = (int)((xb - X0) / CG), j0 = (int)((ya - Y0) / CG), j1 = (int)((yb - Y0) / CG);
    for (int j = j0 < 0 ? 0 : j0; j <= j1 && j < CGY; j++) for (int c = i0 < 0 ? 0 : i0; c <= i1 && c < CGX; c++) {
      double ox = fmin(xb, X0 + (c + 1) * CG) - fmax(xa, X0 + c * CG), oy = fmin(yb, Y0 + (j + 1) * CG) - fmax(ya, Y0 + j * CG);
      if (ox <= 0 || oy <= 0) continue;
      double *q = &dem[j * CGX + c], s = sup[j * CGX + c], u = ov(0, *q - FILL * s), w;
      *q += sign * VD * ox * oy; w = ov(0, *q - FILL * s); *acc += w * w - u * u;
    }
  }
}
static int crosses(const Pin *a, const Pin *b, const Pin *c, const Pin *d) {
  if (fmax(a->x, b->x) < fmin(c->x, d->x) || fmax(c->x, d->x) < fmin(a->x, b->x) || fmax(a->y, b->y) < fmin(c->y, d->y) || fmax(c->y, d->y) < fmin(a->y, b->y)) return 0;
#define O(p, q, r) ((q->x - p->x) * (r->y - p->y) - (q->y - p->y) * (r->x - p->x))
  return O(a, b, c) * O(a, b, d) < 0 && O(c, d, a) * O(c, d, b) < 0;
}
static double decap(const Net *n) {                          /* capacitors near supply pins, and no supply pin without one */
  if (n->kind != 1) return 0;
  double t = 0;
  for (int i = 0; i < n->n; i++) {
    Pin *a = &Q[n->pin[i]]; double m = 1e9;
    if (!a->supply) continue;
    for (int j = 0; j < n->n; j++) { Pin *b = &Q[n->pin[j]]; if (b->supply == 3 - a->supply) { double v = dist(a, b); if (v < m) m = v; } }
    if (m < 1e8) t += m > 12 ? 12 : m;
  }
  return t;
}

/* ---------- incremental evaluation of a change that touches some parts ---------- */
static int *mp, *mn, tok, lp[16], nlp, *ln, nln;             /* marks and lists of touched parts and nets */
static void touch(const Group *g) {
  for (int k = 0; k < g->n; k++) {
    int i = g->m[k]; if (mp[i] == tok) continue;
    mp[i] = tok; lp[nlp++] = i;
    for (int q = P[i].pin0; q < P[i].pin0 + P[i].np; q++) if (Q[q].net >= 0 && mn[Q[q].net] != tok) { mn[Q[q].net] = tok; ln[nln++] = Q[q].net; }
  }
}
static double local(double *hard, double *cong, double sign) {
  double c = 0; *hard = 0;
  for (int a = 0; a < nlp; a++) {
    int i = lp[a]; c += part_fixed(i, hard) + Wn * part_near(i);
    for (int j = 0; j < NP; j++) if (j != i && (mp[j] != tok || j > i)) c += pair(i, j, hard);
  }
  for (int a = 0; a < nln; a++) {
    Net *n = &N[ln[a]]; tree(n);
    c += n->wire * (n->kind ? Wr : 1) + Wd * decap(n);
    if (n->kind) continue;
    for (int e = 0; e < n->ne; e++) for (int m = 0; m < NN; m++) {
      if (N[m].kind || m == ln[a] || (mn[m] == tok && m < ln[a])) continue;
      for (int f = 0; f < N[m].ne; f++) c += Wx * crosses(&Q[n->ea[e]], &Q[n->eb[e]], &Q[N[m].ea[f]], &Q[N[m].eb[f]]);
    }
  }
  for (int a = 0; a < nln; a++) demand(&N[ln[a]], sign, cong);
  for (int a = 0; a < nlp; a++) room(lp[a], sign, cong);
  return c;
}
/* crossings between two touched nets need both trees fresh: rebuild all touched trees first */
static void fresh(void) { for (int a = 0; a < nln; a++) tree(&N[ln[a]]); }

static void report(FILE *f, const char *tag) {
  double hard = 0, wire = 0, rail = 0, dc = 0, soft = 0, esc = 0, cong = 0; int cr = 0, al = 0;
  double wa = Wa, ws = Ws, wq = Wq, sp = 0, h2 = 0; Wa = 0; Ws = 0;
  for (int i = 0; i < NP; i++) for (int j = 0; j < i; j++) sp += pair(i, j, &h2);
  Ws = ws; Wq = 0;
  for (int i = 0; i < NP; i++) { esc += part_fixed(i, &hard); for (int j = 0; j < i; j++) soft += pair(i, j, &hard); }
  Ws = 0; Wa = 1; { double h = 0; for (int i = 0; i < NP; i++) for (int j = 0; j < NP; j++) if (j != i && pair(i, j, &h) < 0) { al++; break; } }
  Wa = wa; Ws = ws; Wq = wq;
  for (int i = 0; i < NN; i++) { tree(&N[i]); if (N[i].kind) rail += N[i].wire; else wire += N[i].wire; dc += decap(&N[i]); }
  for (int i = 0; i < NN; i++) if (!N[i].kind) for (int j = 0; j < i; j++) if (!N[j].kind)
    for (int a = 0; a < N[i].ne; a++) for (int b = 0; b < N[j].ne; b++) cr += crosses(&Q[N[i].ea[a]], &Q[N[i].eb[a]], &Q[N[j].ea[b]], &Q[N[j].eb[b]]);
  for (int i = 0; i < CGX * CGY; i++) { double u = ov(0, dem[i] - FILL * sup[i]); cong += u * u; }
  double nr = 0; for (int i = 0; i < NP; i++) nr += part_near(i);
  double tot = Wn * nr + wire + Wr * rail + Wx * cr + Wd * dc + Wc * cong + soft + sp + esc - Wa * al;
  fprintf(f, "{\"tag\": \"%s\", \"cost\": %.1f, \"wire\": %.1f, \"rail\": %.1f, \"crossings\": %d, \"decap\": %.1f, \"congestion\": %.2f, \"soft_gap\": %.1f, \"spread\": %.1f, \"escape\": %.1f, \"near\": %.1f, \"aligned\": %d, \"parts\": %d, \"hard\": %.4f}\n",
          tag, tot, wire, rail, cr, dc, cong, soft / (Ws > 0 ? Ws : 1), sp / (Wq > 0 ? Wq : 1), esc / (We > 0 ? We : 1), nr, al, NP, hard);
}

static void read_problem(const char *path, const char *bin) {
  FILE *f = fopen(path, "r"); char s[64]; if (!f) die("cannot read the problem");
  if (fscanf(f, "%63s %d %d %lf %lf %lf %lf %lf %lf %lf %d %d %d %d", s, &NX, &NY, &GR, &X0, &Y0, &CX, &CY, &HARD, &SOFT, &NP, &NQ, &NN, &NG) != 14 || strcmp(s, "KPL1")) die("bad header");
  P = xc(NP, sizeof *P); Q = xc(NQ, sizeof *Q); N = xc(NN, sizeof *N); G = xc(NG, sizeof *G);
  for (int i = 0; i < NP; i++) if (fscanf(f, "%d %lf %lf %d %lf %lf", &P[i].side, &P[i].x0, &P[i].y0, &P[i].rot0, &P[i].w, &P[i].h) != 6) die("bad part");
  for (int i = 0; i < NN; i++) if (fscanf(f, "%d", &N[i].kind) != 1) die("bad net");
  int last = -1;
  for (int i = 0; i < NQ; i++) {
    Pin *q = &Q[i]; if (fscanf(f, "%d %d %d %d %lf %lf", &q->part, &q->net, &q->supply, &q->side, &q->lx, &q->ly) != 6) die("bad pin");
    q->x = q->lx; q->y = q->ly;
    if (q->part >= 0) { if (q->part != last) P[q->part].pin0 = i; last = q->part; P[last].np++; }
    if (q->net >= 0) N[q->net].n++;
  }
  for (int i = 0; i < NN; i++) { N[i].pin = xc(N[i].n, sizeof(int)); N[i].ea = xc(N[i].n, sizeof(int)); N[i].eb = xc(N[i].n, sizeof(int)); N[i].n = 0; }
  for (int i = 0; i < NQ; i++) if (Q[i].net >= 0) { Net *n = &N[Q[i].net]; n->pin[n->n++] = i; }
  for (int i = 0; i < NG; i++) {
    if (fscanf(f, "%d", &G[i].n) != 1) die("bad group");
    for (int k = 0; k < G[i].n; k++) { if (fscanf(f, "%d %d %d %d", &G[i].m[k], &G[i].sx[k], &G[i].sy[k], &G[i].d[k]) != 4) die("bad group"); P[G[i].m[k]].grp = i; }
  }
  CGX = (int)ceil(NX * GR / CG); CGY = (int)ceil(NY * GR / CG); dem = xc(CGX * CGY, sizeof(double)); sup = xc(CGX * CGY, sizeof(double));
  for (int i = 0; i < CGX * CGY; i++) if (fscanf(f, "%lf", &sup[i]) != 1) die("bad supply");
  if (fscanf(f, "%d", &NR) != 1) NR = 0;                      /* sorted by part */
  R = xc(NR, sizeof *R); r0 = xc(NP + 1, sizeof(int));
  for (int i = 0; i < NR; i++) {
    if (fscanf(f, "%d %lf %d", &R[i].pin, &R[i].goal, &R[i].n) != 3 || R[i].pin < 0 || R[i].pin >= NQ || Q[R[i].pin].part < 0) die("bad near");
    R[i].x = xc(2 * R[i].n, sizeof(double)); r0[Q[R[i].pin].part + 1]++;
    for (int t = 0; t < 2 * R[i].n; t++) if (fscanf(f, "%lf", &R[i].x[t]) != 1) die("bad near");
  }
  for (int i = 0; i < NP; i++) r0[i + 1] += r0[i];
  fclose(f);
  f = fopen(bin, "rb"); if (!f) die("cannot read the masks");
  unsigned char *b = xc((size_t)NX * NY, 1);
  for (int m = 0; m < 4; m++) {
    int *s2 = xc((size_t)(NX + 1) * (NY + 1), sizeof(int)), w = NX + 1;
    if (fread(b, 1, (size_t)NX * NY, f) != (size_t)NX * NY) die("short mask");
    for (int j = 0; j < NY; j++) for (int i = 0; i < NX; i++) s2[(j + 1) * w + i + 1] = b[j * NX + i] + s2[j * w + i + 1] + s2[(j + 1) * w + i] - s2[j * w + i];
    if (m < 2) sat[m] = s2; else sat2[m - 2] = s2;
  }
  free(b); fclose(f);
}

static double hard_of(Group *g) {
  double h = 0; for (int k = 0; k < g->n; k++) { part_fixed(g->m[k], &h); for (int j = 0; j < NP; j++) if (j != g->m[k]) pair(g->m[k], j, &h); }
  return h;
}

int main(int argc, char **argv) {
  if (argc < 4) die("usage: kpl PROBLEM FIXED_BIN POSES_OUT [options]");
  long moves = 200000; int given = 0; double t1 = 0.02, t0 = 0;
  read_problem(argv[1], argv[2]);
  for (int i = 4; i < argc; i++) {
    char *v = i + 1 < argc ? argv[i + 1] : ""; double x = 0; char k[32];
    if (!strcmp(argv[i], "--moves")) moves = atol(v);
    else if (!strcmp(argv[i], "--seed")) { rs ^= (unsigned long long)atol(v) * 0x9E3779B97F4A7C15ULL; for (int j = 0; j < 20; j++) rnd(); }
    else if (!strcmp(argv[i], "--start")) given = !strcmp(v, "given");
    else if (!strcmp(argv[i], "--t0")) t0 = atof(v);
    else if (!strcmp(argv[i], "--w")) {
      if (sscanf(v, "%31[a-z]=%lf", k, &x) != 2) die("bad --w");
      if (!strcmp(k, "cross")) Wx = x; else if (!strcmp(k, "decap")) Wd = x; else if (!strcmp(k, "cong")) Wc = x; else if (!strcmp(k, "rail")) Wr = x;
      else if (!strcmp(k, "align")) Wa = x; else if (!strcmp(k, "soft")) Ws = x; else if (!strcmp(k, "near")) Wn = x; else if (!strcmp(k, "escape")) We = x; else if (!strcmp(k, "via")) WV = x; else if (!strcmp(k, "spread")) Wq = x; else if (!strcmp(k, "room")) VD = x; else if (!strcmp(k, "fill")) FILL = x; else if (!strcmp(k, "pitch")) PITCH = x; else if (!strcmp(k, "reach")) REACH = x; else die("unknown weight");
    } else die("unknown option");
    i++;
  }
  mp = xc(NP, sizeof(int)); mn = xc(NN, sizeof(int)); ln = xc(NN, sizeof(int));
  for (int i = 0; i < NP; i++) setpose(i, P[i].x0, P[i].y0, P[i].rot0);
  double acc = 0;
  for (int i = 0; i < NN; i++) { tree(&N[i]); demand(&N[i], 1, &acc); }
  for (int i = 0; i < NP; i++) room(i, 1, &acc);
  report(stdout, "input");
  double wid = NX * GR, hei = NY * GR;
  if (moves > 0) {
    for (int i = 0; i < NN; i++) demand(&N[i], -1, &acc);
    for (int i = 0; i < NP; i++) room(i, -1, &acc);
    for (int i = 0; i < NG; i++) {
      Part *p = &P[G[i].m[0]];
      if (given) setgroup(&G[i], p->x0, p->y0, p->rot0);
      else {                                                /* anywhere in the quadrant of the group's first member, not blocked */
        for (int t = 0; t < 4000; t++) {
          double x = X0 + rnd() * wid, y = Y0 + rnd() * hei, h = 0;
          if (G[i].n > 1) { int mx = 0, my = 0; for (int k = 0; k < G[i].n; k++) { mx |= G[i].sx[k] < 0; my |= G[i].sy[k] < 0; }
            if (mx && x > CX) x = 2 * CX - x; if (my && y > CY) y = 2 * CY - y;
            if (mx && p->x0 > CX) x = 2 * CX - x; if (my && p->y0 > CY) y = 2 * CY - y; }
          for (int k = 0; k < G[i].n; k++) G[i].d[k] = k ? ri(2) : 0;
          setgroup(&G[i], x, y, ri(4));
          for (int k = 0; k < G[i].n; k++) part_fixed(G[i].m[k], &h);
          if (h == 0) break;
        }
      }
    }
    for (int i = 0; i < NN; i++) { tree(&N[i]); demand(&N[i], 1, &acc); }
    for (int i = 0; i < NP; i++) room(i, 1, &acc);
    report(stdout, "start");
  }
  double T = t0 > 0 ? t0 : given ? 1.5 : 12, lam = 3, sum = 0; long acc_n = 0;
  if (moves > 0) { t0 = T; }
  for (long it = 0; it < moves; it++) {
    double u = (double)it / moves; T = t0 * pow(t1 / t0, u); lam = 3 * pow(Wo / 3 * 20, u);
    double range = fmax(0.15, (given ? 4 : 18) * pow(1 - u, 1.6));
    int a = ri(NG), b = -1; Group *g = &G[a], *h = NULL; Part *p = &P[g->m[0]];
    double ox = p->x, oy = p->y, x = ox, y = oy, hx = 0, hy = 0, h0, h1, cg = 0; int r = p->rot, or = r, hr = 0, fl = -1;
    double k = rnd();
    if (k < 0.42) { x += (rnd() * 2 - 1) * range; y += (rnd() * 2 - 1) * range; if (rnd() < 0.2) r = ri(4); }
    else if (k < 0.54) r = (r + 1 + ri(3)) & 3;
    else if (k < 0.62 && g->n > 1) fl = 1 + ri(g->n - 1);
    else if (k < 0.78) {                                    /* next to a pin of the same net */
      int f = r0[g->m[0]], e = r0[g->m[0] + 1]; double tx, ty, qx, qy, reach = 2;
      if (f < e && rnd() < 0.6) {                           /* one it has to be near to */
        Near *w = &R[f + ri(e - f)]; int t = ri(w->n);
        tx = w->x[2 * t]; ty = w->x[2 * t + 1]; qx = Q[w->pin].x; qy = Q[w->pin].y; reach = w->goal;
      } else {
        Pin *q = &Q[p->pin0 + ri(p->np)]; if (q->net < 0 || N[q->net].kind == 2) q = &Q[p->pin0 + ri(p->np)];
        if (q->net < 0 || N[q->net].n < 2) continue;
        Net *n = &N[q->net]; Pin *t = &Q[n->pin[ri(n->n)]]; if (t->part == g->m[0] || (n->kind == 1 && t->supply != 1)) continue;
        tx = t->x; ty = t->y; qx = q->x; qy = q->y;
      }
      x = ox + tx - qx + (rnd() * 2 - 1) * reach; y = oy + ty - qy + (rnd() * 2 - 1) * reach; if (rnd() < 0.5) r = ri(4);
    } else if (k < 0.90) {                                  /* line up with, or stand beside, a neighbour */
      int best = -1; double bd = 25;
      for (int j = 0; j < NP; j++) if (P[j].side == p->side && P[j].grp != a) { double d = (P[j].x - ox) * (P[j].x - ox) + (P[j].y - oy) * (P[j].y - oy); if (d < bd && rnd() < 0.6) { bd = d; best = j; } }
      if (best < 0) continue;
      Part *q = &P[best]; r = q->rot + 2 * ri(2);
      if (rnd() < 0.5) { x = q->x; if (rnd() < 0.5) y = q->y + (oy > q->y ? 1 : -1) * (2 * hh(q) + SOFT); } else { y = q->y; if (rnd() < 0.5) x = q->x + (ox > q->x ? 1 : -1) * (2 * hw(q) + SOFT); }
    } else {                                                /* swap two groups of the same shape */
      b = ri(NG); h = &G[b]; Part *q = &P[h->m[0]];
      if (b == a || h->n != g->n || q->side != p->side || fabs(q->w - p->w) > 0.01 || fabs(q->h - p->h) > 0.01) continue;
      hx = q->x; hy = q->y; hr = q->rot;
    }
    tok++; nlp = nln = 0; touch(g); if (h) touch(h);
    double c0 = local(&h0, &cg, -1);
    if (h) { setgroup(g, hx, hy, hr); setgroup(h, ox, oy, or); }
    else { if (fl > 0) g->d[fl] ^= 1; setgroup(g, x, y, r); }
    fresh();
    double c1 = local(&h1, &cg, 1), d = c1 - c0 + lam * (h1 - h0) + Wc * cg;
    if (d <= 0 || rnd() < exp(-d / T)) { sum += d; acc_n++; continue; }
    for (int q = 0; q < nln; q++) demand(&N[ln[q]], -1, &cg);
    for (int q = 0; q < nlp; q++) room(lp[q], -1, &cg);
    if (h) { setgroup(g, ox, oy, or); setgroup(h, hx, hy, hr); }
    else { if (fl > 0) g->d[fl] ^= 1; setgroup(g, ox, oy, or); }
    fresh(); for (int q = 0; q < nln; q++) demand(&N[ln[q]], 1, &cg); for (int q = 0; q < nlp; q++) room(lp[q], 1, &cg);
  }
  /* whatever still touches something goes to the nearest free place */
  int moved = 0, stuck = 0;
  if (moves > 0) for (int pass = 0; pass < 3; pass++) for (int i = 0; i < NG; i++) {
    if (hard_of(&G[i]) <= 1e-9) continue;
    Part *p = &P[G[i].m[0]]; double ox = p->x, oy = p->y; int or = p->rot, ok = 0;
    for (double rad = 0.05; rad < 12 && !ok; rad += 0.05) { int n = (int)(6.3 * rad / 0.1) + 4;
      for (int t = 0; t < n * 2 && !ok; t++) { setgroup(&G[i], ox + rad * cos(6.2832 * (t / 2) / n), oy + rad * sin(6.2832 * (t / 2) / n), or + (t & 1)); ok = hard_of(&G[i]) <= 1e-9; } }
    if (!ok) { setgroup(&G[i], ox, oy, or); stuck++; } else moved++;
  }
  if (moves > 0) { memset(dem, 0, sizeof(double) * CGX * CGY); for (int i = 0; i < NN; i++) { tree(&N[i]); demand(&N[i], 1, &acc); } for (int i = 0; i < NP; i++) room(i, 1, &acc); report(stdout, "placed"); fprintf(stderr, "accepted %ld of %ld, repaired %d, stuck %d\n", acc_n, moves, moved, stuck); }
  FILE *f = fopen(argv[3], "w"); if (!f) die("cannot write");
  for (int i = 0; i < NP; i++) fprintf(f, "%.6f %.6f %d\n", P[i].x, P[i].y, P[i].rot);
  fclose(f); return 0;
}
