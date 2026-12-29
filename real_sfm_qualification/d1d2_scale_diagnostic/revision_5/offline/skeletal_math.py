# -*- coding: ascii -*-
"""Independent skeletal composition for D2 (pure Python 2.7/3; no SFM, no product import).

Hypothesis under test (Astra review, section 2), for local p, q, s and parent world frame P, Q, cumulative scale S:
    P_child = P + rotate(Q, S * p);  Q_child = normalize(Q * q);  S_child = S * s
Route A uses quaternions (XYZW). Route B multiplies 4x4 similarity matrices and never uses S, Q or a route A helper:
the scale is carried inside the matrix and recovered from its determinant. The routes share only this file.
"""
import math
import struct


def f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


def ulps32(a, b):
    """Distance between two numbers in float32 steps."""
    def key(x):
        n = struct.unpack("<i", struct.pack("<f", float(x)))[0]
        return n if n >= 0 else -(n & 0x7fffffff)
    return abs(key(a) - key(b))


def distance(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


# --- route A: quaternions ----------------------------------------------------------------------------------------

def unit(q):
    n = math.sqrt(sum(c * c for c in q))
    if not n > 1e-9:
        raise ValueError("degenerate quaternion")
    return [c / n for c in q]


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]


def rotate(q, v):
    x, y, z, w = q
    tx, ty, tz = 2.0 * (y * v[2] - z * v[1]), 2.0 * (z * v[0] - x * v[2]), 2.0 * (x * v[1] - y * v[0])
    return [v[0] + w * tx + y * tz - z * ty, v[1] + w * ty + z * tx - x * tz, v[2] + w * tz + x * ty - y * tx]


def angle_deg(a, b):
    """Rotation angle between two orientations; atan2 stays accurate near zero, where acos does not."""
    a, b = unit(a), unit(b)
    d = qmul([-a[0], -a[1], -a[2], a[3]], b)
    return math.degrees(2.0 * math.atan2(math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2), abs(d[3])))


def compose(parent, local):
    """parent = (P, Q, S); local = (p, q, s)."""
    (P, Q, S), (p, q, s) = parent, local
    Q = unit(Q)
    moved = rotate(Q, [S * c for c in p])
    return [P[i] + moved[i] for i in range(3)], unit(qmul(Q, unit(q))), S * s


# --- route B: 4x4 similarity matrices ----------------------------------------------------------------------------

def matrix(p, q, s):
    n = sum(c * c for c in q)
    if not n > 1e-18:
        raise ValueError("degenerate quaternion")
    x, y, z, w = q
    k = 2.0 / n
    r = [[1 - k * (y * y + z * z), k * (x * y - z * w), k * (x * z + y * w)],
         [k * (x * y + z * w), 1 - k * (x * x + z * z), k * (y * z - x * w)],
         [k * (x * z - y * w), k * (y * z + x * w), 1 - k * (x * x + y * y)]]
    return [[s * r[i][j] for j in range(3)] + [p[i]] for i in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def mmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def det3(m):
    return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) +
            m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))


def matrix_scale(m):
    return det3(m) ** (1.0 / 3.0)


def matrix_position(m):
    return [m[i][3] for i in range(3)]


def matrix_angle_deg(m, q):
    """Angle between the rotation inside a similarity matrix and an orientation."""
    s, r = matrix_scale(m), matrix([0.0, 0.0, 0.0], q, 1.0)
    d = [[sum(m[k][i] / s * r[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    sine = math.sqrt((d[2][1] - d[1][2]) ** 2 + (d[0][2] - d[2][0]) ** 2 + (d[1][0] - d[0][1]) ** 2)
    return math.degrees(math.atan2(sine, d[0][0] + d[1][1] + d[2][2] - 1.0))
