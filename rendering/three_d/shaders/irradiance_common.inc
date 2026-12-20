// Canonical trilinear L1 SH irradiance probe sampling across GLSL/HLSL/MSL.
// Callers define XU_PROBE_PARAMS and XU_PROBE_AT(idx) before including this header.
#ifndef XU_IRRADIANCE_COMMON_INC
#define XU_IRRADIANCE_COMMON_INC

#ifndef XU_INLINE
#define XU_INLINE
#endif

#ifndef XU_PROBE_PARAMS
#define XU_PROBE_PARAMS
#endif

#ifndef XU_PROBE_AT
#define XU_PROBE_AT(idx) probes[idx]
#endif

XU_INLINE XU_VEC3 xu_sample_irradiance(
    XU_VEC3 wpos,
    XU_VEC3 n,
    XU_VEC4 origin_nx,
    XU_VEC4 spacing_ny,
    XU_VEC4 dims_mode XU_PROBE_PARAMS
) {
    int nx = int(origin_nx.w);
    int ny = int(spacing_ny.w);
    int nz = int(dims_mode.x);
    if (nx <= 0 || ny <= 0 || nz <= 0) return XU_VEC3(0.0, 0.0, 0.0);
    XU_VEC3 rel = (wpos - origin_nx.xyz) / max(spacing_ny.xyz, XU_VEC3(1e-4, 1e-4, 1e-4));
    float fx = clamp(rel.x, 0.0, float(nx - 1));
    float fy = clamp(rel.y, 0.0, float(ny - 1));
    float fz = clamp(rel.z, 0.0, float(nz - 1));
    int x0 = min(int(floor(fx)), nx - 1);
    int y0 = min(int(floor(fy)), ny - 1);
    int z0 = min(int(floor(fz)), nz - 1);
    int x1 = min(x0 + 1, nx - 1);
    int y1 = min(y0 + 1, ny - 1);
    int z1 = min(z0 + 1, nz - 1);
    float tx = fx - float(x0);
    float ty = fy - float(y0);
    float tz = fz - float(z0);
    uint nxy = uint(nx * ny);
    uint ux = uint(nx);
    XU_VEC3 sum_irr = XU_VEC3(0.0, 0.0, 0.0);
    float sum_w = 0.0;
    for (int dz = 0; dz < 2; ++dz) {
        int iz = (dz == 0) ? z0 : z1;
        float wz = (dz == 0) ? (1.0 - tz) : tz;
        for (int dy = 0; dy < 2; ++dy) {
            int iy = (dy == 0) ? y0 : y1;
            float wy = (dy == 0) ? (1.0 - ty) : ty;
            for (int dx = 0; dx < 2; ++dx) {
                int ix = (dx == 0) ? x0 : x1;
                float wx = (dx == 0) ? (1.0 - tx) : tx;
                ProbeShGpu sh = XU_PROBE_AT(uint(iz) * nxy + uint(iy) * ux + uint(ix));
                if (sh.dc.w < 0.5) continue;
                float w = wx * wy * wz;
                XU_VEC3 irr_c = max(sh.dc.xyz + sh.px.xyz * n.x + sh.py.xyz * n.y + sh.pz.xyz * n.z, XU_VEC3(0.0, 0.0, 0.0));
                sum_irr += irr_c * w;
                sum_w += w;
            }
        }
    }
    return (sum_w > 1e-5) ? (sum_irr / sum_w) : XU_VEC3(0.0, 0.0, 0.0);
}

#endif
