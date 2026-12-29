#version 450
// valid: a float array whose length is a specialization constant, then a uint
layout(constant_id = 0) const int N = 1;
layout(location = 0) in vec4 c;
layout(location = 0) out vec4 o[N];
layout(location = 1) out uint u;
void main() { o[0] = c; u = 7; }
