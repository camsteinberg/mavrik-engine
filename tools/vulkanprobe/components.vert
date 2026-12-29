#version 450
// writes two components of location 1
layout(location = 0) out vec4 c;
layout(location = 1) out vec2 lo;
void main() { vec2 p = vec2((gl_VertexIndex << 1) & 2, gl_VertexIndex & 2); gl_Position = vec4(p * 2.0 - 1.0, 0, 1); c = vec4(0.25, 0.5, 0.75, 1); lo = vec2(0); }
