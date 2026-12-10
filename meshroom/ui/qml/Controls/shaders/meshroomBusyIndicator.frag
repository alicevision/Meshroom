#version 440

// Meshroom logo cube that tumbles in 3D: a quarter turn around one of its axes, a rest, a quarter turn
// around another axis, a rest. A quarter turn around an axis of the cube gives back the same cube:
// each rest is the logo pose, so the loop has no jump.
// Compile with: qsb --glsl "120,150" --hlsl 50 --msl 12 -o meshroomBusyIndicator.frag.qsb meshroomBusyIndicator.frag

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float progress;   // Position in the loop, from 0 to 1
    float extent;     // Half of the side of the item, in cube units (the cube goes from -1 to 1)
    float pixelSize;  // Size of a pixel in cube units, for the antialiasing
    vec4 edgeColor;
    vec4 faceColor;
    vec4 lightColor;
};

const float PI = 3.14159265;

// Corners of the cube, and its edges as pairs of corners
const vec3 CORNERS[8] = vec3[8](vec3(-1, -1, -1), vec3(1, -1, -1), vec3(-1, 1, -1), vec3(1, 1, -1),
                                vec3(-1, -1, 1), vec3(1, -1, 1), vec3(-1, 1, 1), vec3(1, 1, 1));
const int EDGE_START[12] = int[12](0, 2, 4, 6, 0, 1, 4, 5, 0, 1, 2, 3);
const int EDGE_END[12] = int[12](1, 3, 5, 7, 2, 3, 6, 7, 4, 5, 6, 7);
// Faces: normal, and the 2 axes along the face
const vec3 FACE_N[6] = vec3[6](vec3(1, 0, 0), vec3(-1, 0, 0), vec3(0, 1, 0), vec3(0, -1, 0), vec3(0, 0, 1), vec3(0, 0, -1));
const vec3 FACE_U[6] = vec3[6](vec3(0, 1, 0), vec3(0, 1, 0), vec3(0, 0, 1), vec3(0, 0, 1), vec3(1, 0, 0), vec3(1, 0, 0));
const vec3 FACE_V[6] = vec3[6](vec3(0, 0, 1), vec3(0, 0, 1), vec3(1, 0, 0), vec3(1, 0, 0), vec3(0, 1, 0), vec3(0, 1, 0));

mat3 rotX(float a) { float c = cos(a), s = sin(a); return mat3(1, 0, 0, 0, c, s, 0, -s, c); }
mat3 rotY(float a) { float c = cos(a), s = sin(a); return mat3(c, 0, -s, 0, 1, 0, s, 0, c); }
mat3 rotZ(float a) { float c = cos(a), s = sin(a); return mat3(c, s, 0, -s, c, 0, 0, 0, 1); }

float easeInOutCubic(float x) {
    return x < 0.5 ? 4.0 * x * x * x : 1.0 - pow(-2.0 * x + 2.0, 3.0) / 2.0;
}

// Distance from p to the segment [a, b]
float segmentDistance(vec2 p, vec2 a, vec2 b) {
    vec2 ab = b - a;
    float t = clamp(dot(p - a, ab) / max(dot(ab, ab), 1e-6), 0.0, 1.0);
    return length(p - a - t * ab);
}

// Signed distance from p to the line (a, b), positive on the inner side given by the orientation
float sideDistance(vec2 p, vec2 a, vec2 b, float orientation) {
    vec2 ab = b - a;
    return orientation * (ab.x * (p.y - a.y) - ab.y * (p.x - a.x)) / max(length(ab), 1e-6);
}

// Premultiplied "over" blending of a color with a coverage on top of dst
vec4 over(vec4 dst, vec3 rgb, float alpha) {
    return vec4(rgb * alpha, alpha) + dst * (1.0 - alpha);
}

void main() {
    // Point in cube units, y up
    vec2 p = (qt_TexCoord0 - 0.5) * 2.0 * extent;
    p.y = -p.y;

    // The two quarter turns, and how much the cube is moving (to show its hidden edges)
    float turn1 = clamp((progress - 0.10) / 0.32, 0.0, 1.0);
    float turn2 = clamp((progress - 0.56) / 0.32, 0.0, 1.0);
    float moving = max(sin(PI * turn1), sin(PI * turn2));

    // Logo pose: the isometric view of the cube, turned for the hexagon to have a flat top
    mat3 view = rotZ(PI / 6.0) * rotX(atan(1.0 / sqrt(2.0))) * rotY(PI / 4.0);
    mat3 m = view * rotX(easeInOutCubic(turn2) * PI * 0.5) * rotY(easeInOutCubic(turn1) * PI * 0.5);
    // Depth of each axis of the cube: a face, edge or corner is in front if one of its faces points to the viewer
    vec3 depth = vec3(m[0].z, m[1].z, m[2].z);
    // Light from the top-left: the top face of the logo pose is fully lit
    vec3 light = normalize(vec3(-0.5, 0.866, 1.2));

    float halfLineWidth = max(0.022, 0.5 * pixelSize);
    float dotRadius = max(0.075, 1.2 * pixelSize);
    vec4 color = vec4(0.0);

    // Faces in front (they do not overlap)
    for (int f = 0; f < 6; ++f) {
        vec3 n = m * FACE_N[f];
        if (n.z <= 0.0)
            continue;
        vec2 q0 = (m * (FACE_N[f] + FACE_U[f] + FACE_V[f])).xy;
        vec2 q1 = (m * (FACE_N[f] - FACE_U[f] + FACE_V[f])).xy;
        vec2 q2 = (m * (FACE_N[f] - FACE_U[f] - FACE_V[f])).xy;
        vec2 q3 = (m * (FACE_N[f] + FACE_U[f] - FACE_V[f])).xy;
        vec2 e0 = q1 - q0, e3 = q3 - q0;
        float orientation = sign(e0.x * e3.y - e0.y * e3.x);
        float d = min(min(sideDistance(p, q0, q1, orientation), sideDistance(p, q1, q2, orientation)),
                      min(sideDistance(p, q2, q3, orientation), sideDistance(p, q3, q0, orientation)));
        float coverage = clamp(0.5 + d / pixelSize, 0.0, 1.0);
        float shade = smoothstep(0.2, 0.95, dot(n, light));
        color = over(color, mix(faceColor.rgb, lightColor.rgb, shade), coverage * faceColor.a);
    }

    // Edges and corners: the hidden ones are only shown while the cube moves
    float hiddenAlpha = 0.4 * moving;
    float edges = 0.0;
    for (int e = 0; e < 12; ++e) {
        vec3 a = CORNERS[EDGE_START[e]];
        vec3 b = CORNERS[EDGE_END[e]];
        vec3 middle = (a + b) * 0.5;
        // The middle of an edge is 0 along the edge: ignore that axis
        middle = depth * middle - 2.0 * (1.0 - abs(middle));
        float front = smoothstep(-0.03, 0.03, max(max(middle.x, middle.y), middle.z));
        float d = segmentDistance(p, (m * a).xy, (m * b).xy);
        float coverage = clamp(0.5 - (d - halfLineWidth) / pixelSize, 0.0, 1.0);
        edges = max(edges, coverage * mix(hiddenAlpha, 1.0, front));
    }
    for (int c = 0; c < 8; ++c) {
        vec3 corner = depth * CORNERS[c];
        float front = smoothstep(-0.03, 0.03, max(max(corner.x, corner.y), corner.z));
        float d = length(p - (m * CORNERS[c]).xy);
        float coverage = clamp(0.5 - (d - dotRadius) / pixelSize, 0.0, 1.0);
        edges = max(edges, coverage * mix(hiddenAlpha, 1.0, front));
    }
    color = over(color, edgeColor.rgb, edges * edgeColor.a);

    fragColor = color * qt_Opacity;
}
