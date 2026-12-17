#include <metal_stdlib>
using namespace metal;

struct Vertex {
    packed_float3 position;
    packed_float3 normal;
    uchar4 joints;
    uchar4 weights;
    uint group, reserved;
};
struct Scene {
    float4x4 vp, lightVP;
    float4 right, up, back, center, key;
    float4 shadows[4]; // contact center in world xyz, radius in meters
    float4 sideWeights, passiveMuscle;
    float4 wristPivots[2], wristTurns[2];
    float4 muscleLeft, muscleRight, breathing;
};
struct Surface {
    float4 position [[position]];
    float3 world, normal;
    float4 material;
    float visibility;
    float2 fiber;
};
float3x3 wristCorrection(float4 q, float t) {
    // Replace the chord between the two rotations with a rotation about the bind wrist.
    // R(q) = I + 2wK + 2K², where K rotates by cross(q.xyz, v).
    float3 a = q.xyz;
    float3x3 k(float3(0,a.z,-a.y),float3(-a.z,0,a.x),float3(a.y,-a.x,0));
    float w = mix(1.0f,q.w,t), n = w*w + t*t*dot(a,a);
    return k * (2*t*(w/n-q.w)) + (k*k) * (2*t*(t/n-1));
}
float4x4 skinMatrix(Vertex v, const device float4x4 *joints, constant Scene &s) {
    if (v.weights.x == 255) return joints[v.joints.x];
    float4 w = float4(v.weights) / 255.0;
    float4x4 t = joints[v.joints.x] * w.x + joints[v.joints.y] * w.y;
    if (v.weights.z != 0) t += joints[v.joints.z] * w.z;
    if (v.weights.w != 0) t += joints[v.joints.w] * w.w;
    uint tag = (v.reserved >> 8) & 255u;
    if (tag == 1u || tag == 2u) {
        float4 pivot = s.wristPivots[tag-1];
        float a = float((v.reserved >> 16) & 255u), b = float(v.reserved >> 24);
        float4x4 parent = joints[uint(pivot.w)];
        float3x3 basis(parent[0].xyz,parent[1].xyz,parent[2].xyz);
        float3x3 delta = basis * wristCorrection(s.wristTurns[tag-1], b/(a+b)) * ((a+b)/255.0f);
        t[0].xyz += delta[0]; t[1].xyz += delta[1]; t[2].xyz += delta[2];
        t[3].xyz -= delta * pivot.xyz;
    }
    return t;
}
// Smooth fields in bind space, in metres. Never split the skin at a material seam.
float belly(float d) {
    float b = max(0.0f, 1.0f - d*d);
    return b*b;
}
float3 shape(float3 p, float4 muscle, float2 breath) {
    float x = abs(p.x), y = p.y, z = p.z;
    float arm = smoothstep(0.135f, 0.179f, x);
    float front = smoothstep(-0.045f, 0.090f, z);
    float ribs = belly((y - 1.235f)/0.225f) * (1.0f-arm) * breath.x;
    float abdomen = belly((y - 1.070f)/0.180f) * (1.0f-arm) * breath.y;
    p.x += p.x * (0.044f*ribs + 0.020f*abdomen);
    p.y += 0.008f*ribs * front;
    p.z += (0.012f*ribs + 0.009f*abdomen) * front;

    // Elbow flexion shortens the anterior belly and lengthens the posterior one.
    float upper = arm * belly((y - 1.255f)/0.133f);
    float flex = muscle.x - 0.24f;
    float biceps = smoothstep(-0.025f, 0.040f, z);
    p.z += upper * flex * (0.004f + 0.010f*biceps);
    p.y += upper * flex * biceps * 0.009f;
    float cap = arm * belly((y - 1.362f)/0.108f) * muscle.z;
    p.x += sign(p.x) * cap * 0.006f;
    p.y += cap * 0.006f;

    // Knee bend and hip folding redistribute thigh, hamstring and glute volume.
    float leg = 1.0f - smoothstep(0.134f, 0.169f, x);
    float thigh = leg * belly((y - 0.670f)/0.208f);
    float knee = muscle.y - 0.15f;
    p.z -= thigh * (0.007f*knee - 0.005f*muscle.w*(1.0f-front));
    p.y += thigh * knee * (0.013f*front - 0.007f);
    p.z -= 0.010f * leg * belly((y - 0.855f)/0.14f) * (1.0f-front) * muscle.w;
    p.z += 0.005f * belly((y - 0.298f)/0.151f) * (1.0f-front) * knee;
    return p;
}
float3 surfacePosition(Vertex v, constant Scene &s) {
    float3 p = float3(v.position);
    if (s.breathing.w == 0) return p; // Equipment stays rigid.
    float4 muscle = mix(s.muscleRight, s.muscleLeft, smoothstep(-0.035f, 0.035f, p.x));
    return shape(p, muscle, s.breathing.xy);
}
// Four sparse pairs per vertex. The first vector stores a displacement
// in micrometres plus a channel ID. Two short2 fields keep the stride at 12 bytes.
struct ShapeSlot { short2 xy, zChannel; char4 normal; };
float shapeWeight(int channel, constant Scene &s) {
    if (channel == 1) return s.breathing.x;
    if (channel == 2) return s.breathing.y;
    if (channel == 11) return s.breathing.z;
    if (channel >= 3 && channel <= 6) return s.muscleLeft[channel-3];
    if (channel >= 7 && channel <= 10) return s.muscleRight[channel-7];
    return 0;
}
float3 deform(uint id, Vertex v, constant Scene &s, const device ShapeSlot *keys, thread float3 &normal) {
    if (s.breathing.w != 2) return surfacePosition(v, s);
    float3 p = float3(v.position);
    for (uint slot=0; slot<4; ++slot) {
        ShapeSlot key = keys[id*4 + slot];
        if (key.zChannel.y == 0) break;
        float w = shapeWeight(key.zChannel.y, s);
        p += float3(short3(key.xy, key.zChannel.x)) * (0.000001f*w);
        normal += float3(key.normal.xyz) * (0.008f*w);
    }
    return p;
}
vertex float4 shadowVertex(uint id [[vertex_id]],
                           const device Vertex *mesh [[buffer(0)]],
                           constant Scene &s [[buffer(1)]],
                           const device float4x4 *joints [[buffer(2)]],
                           const device ShapeSlot *keys [[buffer(4)]]) {
    Vertex v = mesh[id];
    float3 normal = float3(v.normal);
    return s.lightVP * (skinMatrix(v,joints,s) * float4(deform(id,v,s,keys,normal),1));
}
float lightVisibility(float3 p, constant Scene &s, depth2d<float> shadow) {
    float3 sc = (s.lightVP*float4(p,1)).xyz;
    float2 uv = sc.xy*float2(0.5,-0.5)+0.5;
    if (any(uv<0.0) || any(uv>1.0) || sc.z<=0.0 || sc.z>=1.0) return 1.0;
    constexpr sampler smp(coord::normalized, address::clamp_to_edge, filter::linear, compare_func::less_equal);
    float radius = 1.35 / float(shadow.get_width());
    float result = 0;
    for (int i=-1;i<=1;i++)
        for (int j=-1;j<=1;j++)
            result += shadow.sample_compare(smp,uv+radius*float2(i,j),sc.z-0.0015);
    return result/9.0;
}
vertex Surface bodyVertex(uint id [[vertex_id]],
                          const device Vertex *mesh [[buffer(0)]],
                          constant Scene &s [[buffer(1)]],
                          const device float4x4 *joints [[buffer(2)]],
                          const device float4 *palette [[buffer(3)]],
                          const device ShapeSlot *keys [[buffer(4)]]) {
    Vertex v = mesh[id];
    float4x4 t = skinMatrix(v,joints,s);
    float3 normal = float3(v.normal);
    float4 world = t * float4(deform(id,v,s,keys,normal),1);
    // Cofactor columns give the inverse-transpose normal direction under weighted
    // skinning and under the nonuniform scaling of authored equipment transforms.
    float3 a = t[0].xyz, b = t[1].xyz, c = t[2].xyz;
    float3x3 normalMatrix(cross(b,c), cross(c,a), cross(a,b));
    Surface out;
    out.position = s.vp * world;
    out.world = world.xyz;
    out.normal = normalMatrix * normal * (dot(a,cross(b,c)) < 0 ? -1.0 : 1.0);
    float4 material = palette[v.group];
    if (material.w < 0) {
        float fraction = 1.0;
        if (material.w < -2.0) {
            fraction = mix(s.sideWeights.y,s.sideWeights.x,smoothstep(-0.01,0.01,v.position.x));
            material.w += 2.0;
        }
        material.rgb = mix(s.passiveMuscle.rgb, material.rgb, fraction);
    }
    material.w = abs(material.w);
    out.material = material;
    uint baked = v.reserved & 255u;
    bool hasFiber = ((v.reserved >> 8) & 255u) == 3u;
    out.fiber = float2(hasFiber ? float(v.reserved >> 16) / 16384.0f : 0.0f, hasFiber ? 1.0f : 0.0f);
    out.visibility = baked == 0u ? 1.0 : float(baked-1u)/254.0;
    return out;
}
fragment float4 bodyFragment(Surface in [[stage_in]], constant Scene &s [[buffer(1)]], depth2d<float> shadow [[texture(0)]]) {
    float3 n = normalize(in.normal), v = s.back.xyz;
    float3 key = s.key.xyz;
    float3 fill = normalize(0.7*s.right.xyz + 0.3*float3(0,1,0) + 0.43*v);
    float lambert = max(dot(n,key),0.0);
    float wrap = clamp(0.28 + 0.72*dot(n,fill),0.0,1.0);
    float sky = 0.5+0.5*n.y;
    float ambient = (0.25 + 0.14*sky + 0.12*wrap) * mix(0.48,1.0,in.visibility);
    float direct = 0.76*lambert * mix(0.78,1.0,in.visibility);
    direct *= mix(0.60,1.0,lightVisibility(in.world,s,shadow));
    // Fade subpixel fascicles in a small embedded viewport. The pattern follows the posed surface.
    float phase = in.fiber.x * 136.0f;
    float resolved = 1.0f - smoothstep(0.15f, 0.48f, fwidth(phase));
    float fiber = 1.0f + in.fiber.y * resolved * (0.050f*cos(phase*6.283185f) + 0.022f*cos(phase*12.56637f));
    float3 color = in.material.rgb * (ambient + direct) * fiber;
    float spec = pow(max(dot(n,normalize(key+v)),0.0),36.0);
    color += in.material.w*(0.13*spec + 0.045*pow(1.0-abs(dot(n,v)),3.0));
    return float4(color,1);
}
struct Background { float4 position [[position]]; float2 uv; };
vertex Background stageVertex(uint id [[vertex_id]]) {
    float2 uv = float2((id<<1)&2,id&2);
    return {float4(uv*2.0-1.0,0.999,1), uv*2.0-1.0};
}
struct Ground { float4 color [[color(0)]]; float depth [[depth(any)]]; };
fragment Ground stageFragment(Background in [[stage_in]], constant Scene &s [[buffer(1)]], depth2d<float> shadow [[texture(0)]]) {
    float2 uv = in.uv;
    float depth = 1.0;
    float3 base = mix(float3(0.032,0.043,0.061),float3(0.064,0.081,0.104),clamp(0.45 - uv.y*0.26,0.0,1.0));
    float3 rayOrigin = s.center.xyz + s.right.xyz*(uv.x*s.right.w) + s.up.xyz*(uv.y*s.up.w) + s.back.xyz*8.0;
    if (s.back.y > 0.0001) {
        float t = rayOrigin.y/s.back.y;
        float3 hit = rayOrigin - s.back.xyz*t;
        float2 floorAt = hit.xz;
        if (t > 0.0) {
            depth = clamp((s.vp * float4(hit,1)).z + 0.0004,0.0,1.0);
            float fade = exp(-0.48*length(floorAt - s.center.xz));
            float2 grid = abs(fract(floorAt*2.0+0.5)-0.5) / max(fwidth(floorAt*2.0),float2(0.001));
            base += 0.008*(1.0-min(min(grid.x,grid.y),1.0))*fade;
            float occlusion = 0.0;
            for (uint i=0;i<4;i++) {
                float4 p = s.shadows[i];
                float h = max(0.0,p.y);
                float radius = max(p.w + h*0.22,0.001);
                float2 d = (floorAt-p.xz)/radius;
                occlusion += 0.46*exp(-dot(d,d))*exp(-h*4.0);
            }
            base *= (1.0-clamp(occlusion,0.0,0.68)) * mix(0.44,1.0,lightVisibility(hit,s,shadow));
        }
    }
    return {float4(base,1), depth};
}
