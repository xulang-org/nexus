// Canonical clustered light grid index helper (16x16x24, log or linear Z slice).
#ifndef XU_CLUSTER_COMMON_INC
#define XU_CLUSTER_COMMON_INC

#ifndef XU_INLINE
#define XU_INLINE
#endif

XU_INLINE uint xu_cluster_index(
    XU_VEC2 frag_xy,
    float view_depth,
    XU_VEC4 screen_depth,
    XU_VEC4 grid_mode,
    XU_VEC4 log_info
) {
    uint cx = max(uint(grid_mode.x), 1u);
    uint cy = max(uint(grid_mode.y), 1u);
    uint cz = max(uint(grid_mode.z), 1u);
    uint tx = min(uint(max(0.0, floor(frag_xy.x / max(screen_depth.x, 1.0) * float(cx)))), cx - 1u);
    uint ty = min(uint(max(0.0, floor(frag_xy.y / max(screen_depth.y, 1.0) * float(cy)))), cy - 1u);
    float z_near = screen_depth.z;
    float z_far = screen_depth.w;
    float vd = clamp(view_depth, z_near, z_far);
    float norm_z = grid_mode.w < 0.5
        ? clamp(log(max(vd, z_near) / max(z_near, 1e-6)) / max(log_info.x, 1e-6), 0.0, 0.999999)
        : clamp((vd - z_near) / max(z_far - z_near, 1e-6), 0.0, 0.999999);
    uint tz = min(uint(max(0.0, floor(norm_z * float(cz)))), cz - 1u);
    return (tz * cy + ty) * cx + tx;
}

#endif
