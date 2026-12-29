#version 450
// reads the other two components of location 1
layout(location = 0) in vec4 c;
layout(location = 1) in vec2 lo;
layout(location = 1, component = 2) in vec2 hi;
layout(location = 0) out vec4 o;
void main() { o = c; o.x += lo.x + hi.y; }
