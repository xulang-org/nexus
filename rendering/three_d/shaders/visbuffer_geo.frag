#version 450

layout(location = 0) flat in uint meshlet_id;
layout(location = 1) flat in uint cull_mode;
layout(location = 0) out uint out_vis;

void main() {
    if ((cull_mode == 1u && !gl_FrontFacing) || (cull_mode == 2u && gl_FrontFacing)) discard;
    out_vis = (((meshlet_id & 0xFFFFFFu) << 8u) | (uint(gl_PrimitiveID) & 0xFFu)) + 1u;
}
