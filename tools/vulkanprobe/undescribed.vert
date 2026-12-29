#version 450
// reads locations 3, 4 and 5, which the pipeline does not describe
layout(location = 0) in vec2 pos;
layout(location = 3) in vec4 f;
layout(location = 4) in uvec4 u;
layout(location = 5) in ivec4 s;
layout(location = 0) out vec4 c;
void main() { gl_Position = vec4(pos, 0, 1); c = vec4(f.x + 0.25, float(u.y) + 0.5, float(s.z) + 0.75, 1); }
