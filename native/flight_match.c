/* Optional Windows accelerator for ArcScout.
 * Only scores the early portion of a candidate path. Robot attribution,
 * final fitting, cross-view matching and outcomes remain in Python.
 * Each call is synchronous. No allocations, globals, I/O or retained pointers.
 */
#include <math.h>
#include <stdint.h>
#include <stddef.h>
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

static double clip(double n, double lo, double hi) {
    return n < lo ? lo : n > hi ? hi : n;
}

/* For each frame the data between offsets[i] and offsets[i+1] contains
 * moving points in their original order. Negative confidence means reserved.
 * The entry order is the tie breaker used by arcfit.Search.sample. */
static double trial(const double *clock, const int32_t *offsets,
                    const double *xy, int first, int end, int which,
                    double deadline, double x, double y, double vx,
                    double vy, double g, double cost) {
    const double gate = .84;
    const int n = end - first;
    int hits = 0;
    double sum = 0., compensation = 0., last = -1.;
    for (int i = first; i < end; ++i) {
        const double dt = clock[i] - clock[first];
        if ((dt > deadline && hits < 3) || hits + (end-i) < .44*n)
            return -1.;
        const double px = x + dt * vx, py = y + dt * (vy + dt*g);
        double best = gate*gate;
        int winner = -1;
        for (int k = offsets[i]; k < offsets[i+1]; ++k) {
            const double *p = xy + 4*k;
            if (p[3] < 0.) continue;
            const double u = p[0]-px;
            if (fabs(u) > gate) continue;
            const double v = p[1]-py;
            if (fabs(v) > gate) continue;
            const double error = u*u + v*v + .04*fabs(p[2]-1.) - .028*p[3];
            if (error < best) {
                best = error;
                winner = k;
            }
        }
        if (i == first && winner != which) return -1.;
        if (winner < 0) continue;
        ++hits;
        last = dt;
        const double term = 1. + .20*xy[4*winner+3] - .81*sqrt(best > 0. ? best : 0.);
        const double next = sum + term;
        if (fabs(sum) >= fabs(term)) compensation += (sum-next) + term;
        else compensation += (term-next) + sum;
        sum = next;
    }
    if (hits < 5 || hits < .44*n || last < .15) return -1.;
    return (sum + compensation)/n - .11*cost;
}

API int search_v1(const double *clock, const int32_t *offsets,
                  const double *xy, int rows, int points,
                  int first, int end, int index, const int32_t *pairs, int count,
                  double hx, double hy, double span, double cost,
                  double deadline, double *output) {
    if (!clock || !offsets || !xy || !pairs || !output ||
        rows < 1 || rows > 16384 || points < 1 || points > 5000000 ||
        first < 0 || end > rows || first>=end || index < 0 ||
        count < 1 || count > 3) return -1;
    for (int i = first; i < end; ++i) {
        if (offsets[i] < 0 || offsets[i] > offsets[i+1] || offsets[i+1] > points)
            return -1;
    }
    if (index >= offsets[first+1] - offsets[first]) return -1;
    const int which = offsets[first]+index;
    const double x = xy[4*which], y = xy[4*which+1];
    const double tx = hx-x, ty = y-hy;
    double best = -1.;
    for (int z = 0; z < count; ++z) {
        const int a = pairs[2*z], b = pairs[2*z+1];
        if (a <= first || b <= a) continue;
        if (b >= end) return -1;
        const double da = clock[a]-clock[first], db = clock[b]-clock[first];
        if (da < .05 || db-da < .05) continue;
        const double alpha = clip((db/.42)*(db/.42),.15,.90);
        for (int k = offsets[b]; k < offsets[b+1]; ++k) {
            const double dx = xy[4*k]-x, dy = xy[4*k+1]-y;
            if (-dy < fmax(2.7,fmax(db*8.,ty*.38)) || -dy > db*103.) continue;
            if (fabs(dx) > db*(fabs(tx)*2.5+10.)+.8) continue;
            const double vx = dx/db;
            if (vx*tx < -fmax(5.,fabs(tx)*3.2) ||
                fabs(vx-tx) > fmax(10.,fabs(tx)*1.4)) continue;
            const double ex = x+da*vx, ey = y+dy*da/db;
            for (int j = offsets[a]; j < offsets[a+1]; ++j) {
                if (fabs(xy[4*j]-ex) > .96+.07*fabs(dx) || y-xy[4*j+1] < da*10.)
                    continue;
                const double raw = (ey-xy[4*j+1])/(da*(db-da));
                if (raw <= 5. || raw >= 84.) continue;
                const double g = 35. + (raw-35.)*alpha, vy = dy/db - g*db;
                if (vy <= -98. || vy >= -11.) continue;
                const double peak = -vy/(2.*g);
                if (peak <= .16 || peak >= 1.24 || y+.5*vy*peak > hy+1.25 ||
                    fabs(x+vx*peak-hx) > fmax(span*1.6,fabs(tx)*.9)) continue;
                const double rank = trial(clock,offsets,xy,first,end,which,deadline,
                                            x,y,vx,vy,g,cost);
                if (rank > best) {
                    output[0]=x; output[1]=y; output[2]=vx;
                    output[3]=vy; output[4]=0.; output[5]=g;
                    best=rank;
                }
                if (rank > .992) return 1;
            }
        }
    }
    return best > -1. ? 1 : 0;
}
