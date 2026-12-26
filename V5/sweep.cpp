// Offline only. Mirror the detailed Metal bind corrections and skin matrices
// for the subset of vertices that can move. Wrist twist vertices are locked.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

struct Vector {
    double x, y, z;
    Vector operator+(Vector b) const { return {x+b.x, y+b.y, z+b.z}; }
    Vector operator-(Vector b) const { return {x-b.x, y-b.y, z-b.z}; }
    Vector operator*(double t) const { return {x*t, y*t, z*t}; }
    double dot(Vector b) const { return x*b.x + y*b.y + z*b.z; }
    Vector cross(Vector b) const { return {y*b.z-z*b.y, z*b.x-x*b.z, x*b.y-y*b.x}; }
};

struct Transform {
    Vector x, y, z, offset;
    Vector apply(Vector p) const {
        return Vector{x.dot(p), y.dot(p), z.dot(p)} + offset;
    }
};

struct Box {
    Vector x, y, z, center, half;
    double distance(Vector p) const {
        // An oriented box also encloses rounded implements. L-infinity
        // separation is a conservative lower bound on exterior clearance.
        Vector d = p - center;
        return std::max({std::abs(x.dot(d))-half.x,
                         std::abs(y.dot(d))-half.y, std::abs(z.dot(d))-half.z});
    }
};

struct Corrective {
    Vector delta;
    double channel;
};

struct Vertex {
    Vector rest;
    double joints[4], weights[4];
    Corrective keys[4];
    Vector bind(const double *motion) const {
        Vector p = rest;
        for (auto key : keys) {
            p = p + key.delta * motion[int(key.channel)];
        }
        return p;
    }
    Vector packed(Vector delta, const double *motion) const {
        Vector p = {float(rest.x+delta.x), float(rest.y+delta.y), float(rest.z+delta.z)};
        for (auto key : keys) {
            auto d = key.delta * motion[int(key.channel)];
            p = {float(p.x+float(d.x)), float(p.y+float(d.y)), float(p.z+float(d.z))};
        }
        return p;
    }
};
static_assert(sizeof(Vertex) == 27*sizeof(double) && sizeof(Transform) == 12*sizeof(double)
              && sizeof(Box) == 15*sizeof(double), "Unexpected matrix layout");

extern "C" int sweep(int count, int frames, int parts, const Vertex *vertices,
                     const Transform *skin, const double *motion, const Box *equipment,
                     double *margin) {
    for (int f=0; f<frames; ++f) {
        for (int i=0; i<count; ++i) {
            const auto &v = vertices[i];
            Vector p = v.bind(motion);
            Vector q{};
            for (int j=0; j<4; ++j) {
                if (v.weights[j] > 0)
                    q = q + skin[int(v.joints[j])].apply(p) * v.weights[j];
            }
            if (!std::isfinite(q.x+q.y+q.z)) return -1;
            double d = q.y;
            for (int j=0; j<parts; ++j) d = std::min(d, equipment[j].distance(q));
            margin[i] = std::min(margin[i], d);
        }
        skin += 51;
        motion += 12;
        equipment += parts;
    }
    return 0;
}

// The signed area projected onto the V4 face normal is a quadratic in
// the shape coefficient. Check both ends and the interior minimum at
// rest, each individual corrective extreme, and all simultaneous extremes.
extern "C" double winding(int count, int faces, const Vertex *vertices,
                          const uint32_t *indices, const Vector *offsets) {
    std::vector<Vector> positions(count), narrow(count), broad(count);
    double minimum = 1;
    for (int mode=0; mode<13; ++mode) {
        double weights[12] = {};
        for (int j=1; j<12; ++j) weights[j] = (mode == 12 || mode == j);
        for (int i=0; i<count; ++i) {
            positions[i] = vertices[i].bind(weights);
            narrow[i] = vertices[i].packed(offsets[i] * -1.5, weights);
            broad[i] = vertices[i].packed(offsets[i] * 1.5, weights);
        }
        for (int i=0; i<faces; ++i) {
            auto a=indices[3*i], b=indices[3*i+1], c=indices[3*i+2];
            auto u=positions[b]-positions[a], v=positions[c]-positions[a];
            auto du=offsets[b]-offsets[a], dv=offsets[c]-offsets[a];
            auto base=(vertices[b].rest-vertices[a].rest).cross(vertices[c].rest-vertices[a].rest);
            double q = u.cross(v).dot(base);
            double x = du.cross(dv).dot(base);
            double y = (du.cross(v) + u.cross(dv)).dot(base);
            double area = q + 2.25*x - 1.5*std::abs(y);
            if (x > 0 && std::abs(y) < 3*x)
                area = std::min(area, q-y*y/(4*x));
            for (const auto *p : {narrow.data(), broad.data()})
                area = std::min(area, (p[b]-p[a]).cross(p[c]-p[a]).dot(base));
            if (!(q > 0 && area > 0)) return -1;
            minimum = std::min(minimum, area / q);
        }
    }
    return minimum;
}
