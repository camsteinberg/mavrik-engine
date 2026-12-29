#version 450
// reads locations 10, 11 and 12, which plain.vert does not write
layout(location = 0) in vec4 c;
layout(location = 10) in vec3 f;
layout(location = 11) flat in uint u;
layout(location = 12) flat in ivec2 s;
layout(location = 0) out vec4 o;
void main() { o = c; o.x += f.y + float(u) + float(s.y); }
