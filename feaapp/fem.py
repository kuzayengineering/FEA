"""10-node tetrahedron finite elements: shape functions, stiffness, stresses.

Strain and stress are stored as 6-vectors:
    [xx, yy, zz, xy, yz, xz]   (engineering shear strain for the last three)
"""
import numpy as np
import scipy.sparse as sp

# ---------------------------------------------------------------------------
# Reference element (Gmsh node order)
# ---------------------------------------------------------------------------
TET_EDGES = np.array([[0, 1], [1, 2], [2, 0], [3, 0], [3, 2], [3, 1]])
TRI_EDGES = np.array([[0, 1], [1, 2], [2, 0]])


def tet10_N(xi):
    """Shape functions at points xi (n,3) -> (n,10)."""
    xi = np.atleast_2d(xi)
    L = np.c_[1 - xi.sum(1), xi]
    N = np.empty((len(xi), 10))
    N[:, :4] = L * (2 * L - 1)
    for k, (a, b) in enumerate(TET_EDGES):
        N[:, 4 + k] = 4 * L[:, a] * L[:, b]
    return N


def tet10_dN(xi):
    """Shape function derivatives dN/dxi at points xi (n,3) -> (n,10,3)."""
    xi = np.atleast_2d(xi)
    L = np.c_[1 - xi.sum(1), xi]
    dL = np.array([[-1, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1.]])  # dL_i/dxi
    d = np.empty((len(xi), 10, 3))
    for i in range(4):
        d[:, i] = (4 * L[:, i] - 1)[:, None] * dL[i]
    for k, (a, b) in enumerate(TET_EDGES):
        d[:, 4 + k] = 4 * (L[:, a, None] * dL[b] + L[:, b, None] * dL[a])
    return d


def tri6_N(s):
    s = np.atleast_2d(s)
    L = np.c_[1 - s.sum(1), s]
    N = np.empty((len(s), 6))
    N[:, :3] = L * (2 * L - 1)
    for k, (a, b) in enumerate(TRI_EDGES):
        N[:, 3 + k] = 4 * L[:, a] * L[:, b]
    return N


def tri6_dN(s):
    s = np.atleast_2d(s)
    L = np.c_[1 - s.sum(1), s]
    dL = np.array([[-1, -1], [1, 0], [0, 1.]])
    d = np.empty((len(s), 6, 2))
    for i in range(3):
        d[:, i] = (4 * L[:, i] - 1)[:, None] * dL[i]
    for k, (a, b) in enumerate(TRI_EDGES):
        d[:, 3 + k] = 4 * (L[:, a, None] * dL[b] + L[:, b, None] * dL[a])
    return d


# 4-point Gauss rule for tets (exact for quadratics)
_a, _b = 0.5854101966249685, 0.1381966011250105
TET_QP = np.array([[_b, _b, _b], [_a, _b, _b], [_b, _a, _b], [_b, _b, _a]])
TET_QW = np.full(4, 1 / 24)
# 6-point rule for triangles (exact for degree 4)
TRI_QP = np.array([[.445948490915965, .445948490915965], [.108103018168070, .445948490915965],
                   [.445948490915965, .108103018168070], [.091576213509771, .091576213509771],
                   [.816847572980459, .091576213509771], [.091576213509771, .816847572980459]])
TRI_QW = np.array([.223381589678011] * 3 + [.109951743655322] * 3) / 2

N_QP = tet10_N(TET_QP)          # (4,10)
DN_QP = tet10_dN(TET_QP)        # (4,10,3)
N_TQ = tri6_N(TRI_QP)           # (6,6)
DN_TQ = tri6_dN(TRI_QP)         # (6,6,2)

# Linear extrapolation from the 4 Gauss points to the 4 corner nodes
_Lq = np.c_[1 - TET_QP.sum(1), TET_QP]       # value of corner functions at QPs
EXTRAP = np.linalg.inv(_Lq)                  # corner = EXTRAP @ qp


def tet10_detj(P, tets, check_corners=False):
    pts = TET_QP
    if check_corners:
        pts = np.vstack([TET_QP, [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]])
    dN = tet10_dN(pts)
    J = np.einsum("eia,qik->eqak", P[tets], dN)
    return np.linalg.det(J)


# ---------------------------------------------------------------------------
# Material
# ---------------------------------------------------------------------------
MVEC = np.array([1, 1, 1, 0, 0, 0.])
PDEV = np.diag([1, 1, 1, .5, .5, .5]) - np.outer(MVEC, MVEC) / 3


def elastic_D(E, nu):
    G = E / (2 * (1 + nu))
    K = E / (3 * (1 - 2 * nu))
    return K * np.outer(MVEC, MVEC) + 2 * G * PDEV


def von_mises(s):
    return np.sqrt(0.5 * ((s[..., 0] - s[..., 1]) ** 2 + (s[..., 1] - s[..., 2]) ** 2 +
                          (s[..., 2] - s[..., 0]) ** 2) + 3 * (s[..., 3:] ** 2).sum(-1))


def principal(s):
    """Principal stresses, largest first. s (...,6) -> (...,3)."""
    T = np.empty(s.shape[:-1] + (3, 3))
    T[..., 0, 0], T[..., 1, 1], T[..., 2, 2] = s[..., 0], s[..., 1], s[..., 2]
    T[..., 0, 1] = T[..., 1, 0] = s[..., 3]
    T[..., 1, 2] = T[..., 2, 1] = s[..., 4]
    T[..., 0, 2] = T[..., 2, 0] = s[..., 5]
    return np.linalg.eigvalsh(T)[..., ::-1]


def tresca(s):
    p = principal(s)
    return p[..., 0] - p[..., 2]


# ---------------------------------------------------------------------------
# Element geometry
# ---------------------------------------------------------------------------
class TetGeometry:
    """Gradients of the shape functions at the Gauss points of every element."""

    def __init__(self, P, tets, chunk=20000):
        self.P, self.tets = P, tets
        ne = len(tets)
        self.ne, self.nn, self.N = ne, len(P), 3 * len(P)
        self.G = np.empty((ne, 4, 10, 3))
        self.WD = np.empty((ne, 4))
        for s in range(0, ne, chunk):
            e = slice(s, s + chunk)
            J = np.einsum("eia,qik->eqak", P[tets[e]], DN_QP)
            dJ = np.linalg.det(J)
            if (dJ <= 0).any():
                raise ValueError("The mesh has inverted elements. Try a finer or coarser mesh.")
            Ji = np.linalg.inv(J)
            self.G[e] = np.einsum("qik,eqka->eqia", DN_QP, Ji)
            self.WD[e] = dJ * TET_QW
        self.dofs = (3 * tets[:, :, None] + np.arange(3)).reshape(ne, 30)
        self.chunk = chunk
        iu, ju = np.triu_indices(30)
        self.iu, self.ju = iu, ju

    @property
    def volume(self):
        return float(self.WD.sum())

    def B(self, e):
        """Strain-displacement matrices for elements e -> (n,4,6,30)."""
        G = self.G[e]
        n = G.shape[0]
        B = np.zeros((n, 4, 6, 30))
        gx, gy, gz = G[..., 0], G[..., 1], G[..., 2]
        B[:, :, 0, 0::3] = gx
        B[:, :, 1, 1::3] = gy
        B[:, :, 2, 2::3] = gz
        B[:, :, 3, 0::3] = gy
        B[:, :, 3, 1::3] = gx
        B[:, :, 4, 1::3] = gz
        B[:, :, 4, 2::3] = gy
        B[:, :, 5, 0::3] = gz
        B[:, :, 5, 2::3] = gx
        return B

    def chunks(self):
        for s in range(0, self.ne, self.chunk):
            yield slice(s, min(s + self.chunk, self.ne))

    def strain(self, u):
        out = np.empty((self.ne, 4, 6))
        for e in self.chunks():
            out[e] = np.einsum("eqij,ej->eqi", self.B(e), u[self.dofs[e]])
        return out

    def stiffness(self, D):
        """Upper triangle of the stiffness matrix (CSR).

        D is either one 6x6 matrix or one per Gauss point (ne,4,6,6)."""
        K = None
        per_point = D.ndim == 4
        for e in self.chunks():
            B = self.B(e)
            if per_point:
                DB = np.einsum("eqab,eqbj->eqaj", D[e], B)
            else:
                DB = np.einsum("ab,eqbj->eqaj", D, B)
            Ke = np.einsum("eqai,eqaj,eq->eij", B, DB, self.WD[e], optimize=True)
            Ke = Ke[:, self.iu, self.ju]
            r = self.dofs[e][:, self.iu]
            c = self.dofs[e][:, self.ju]
            sw = r > c
            r, c = np.where(sw, c, r), np.where(sw, r, c)
            k = sp.coo_matrix((Ke.ravel(), (r.ravel(), c.ravel())), shape=(self.N, self.N)).tocsr()
            K = k if K is None else K + k
            del B, DB, Ke, r, c, sw
        return K

    def internal_force(self, sig):
        f = np.zeros(self.N)
        for e in self.chunks():
            fe = np.einsum("eqij,eqi,eq->ej", self.B(e), sig[e], self.WD[e])
            np.add.at(f, self.dofs[e].ravel(), fe.ravel())
        return f

    def body_force(self, b):
        """Consistent nodal forces for a uniform body force b (force/volume, 3-vector)."""
        w = np.einsum("qi,eq->ei", N_QP, self.WD)      # (ne,10)
        f = np.zeros(self.N)
        for k in range(3):
            np.add.at(f, 3 * self.tets.ravel() + k, (w * b[k]).ravel())
        return f

    def nodal_average(self, qp_vals):
        """Gauss point values (ne,4,m) -> averaged node values (nn,m).

        Values are extrapolated linearly to the corners of each element, then
        averaged over the elements meeting at each node. Mid-side nodes take
        the mean of their two corners."""
        corner = np.einsum("ij,ejm->eim", EXTRAP, qp_vals)        # (ne,4,m)
        m = qp_vals.shape[2]
        acc = np.zeros((self.nn, m))
        cnt = np.zeros(self.nn)
        np.add.at(acc, self.tets[:, :4].ravel(), corner.reshape(-1, m))
        np.add.at(cnt, self.tets[:, :4].ravel(), 1)
        out = np.zeros((self.nn, m))
        has = cnt > 0
        out[has] = acc[has] / cnt[has, None]
        for k, (a, b) in enumerate(TET_EDGES):
            mid = self.tets[:, 4 + k]
            out[mid] = 0.5 * (out[self.tets[:, a]] + out[self.tets[:, b]])
        return out


# ---------------------------------------------------------------------------
# Surface (6-node triangle) integration
# ---------------------------------------------------------------------------
class SurfaceSet:
    """A set of outside-surface triangles, with points, normals and areas."""

    def __init__(self, P, tris):
        self.tris = tris
        X = P[tris]                                            # (nt,6,3)
        self.xq = np.einsum("qi,tia->tqa", N_TQ, X)
        t1 = np.einsum("qi,tia->tqa", DN_TQ[:, :, 0], X)
        t2 = np.einsum("qi,tia->tqa", DN_TQ[:, :, 1], X)
        nrm = np.cross(t1, t2)
        ln = np.linalg.norm(nrm, axis=2)
        self.nq = nrm / np.maximum(ln, 1e-300)[..., None]      # unit outward normal at qps
        self.dA = ln * TRI_QW                                  # (nt,6)
        self.area_t = self.dA.sum(1)
        self.area = float(self.area_t.sum())
        self.centroid_t = X[:, :3].mean(1)
        n = (self.nq * self.dA[..., None]).sum(1)
        self.normal_t = n / np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]
        self.nodes = np.unique(tris)

    def load_vector(self, N, traction):
        """traction: function (xq (nt,6,3), nq (nt,6,3)) -> (nt,6,3)."""
        t = traction(self.xq, self.nq)
        fe = np.einsum("qi,tqa,tq->tia", N_TQ, t, self.dA)
        f = np.zeros(N)
        np.add.at(f, (3 * self.tris[:, :, None] + np.arange(3)).ravel(), fe.ravel())
        return f

    def tributary(self, nn):
        """Area belonging to each node (equal share of each triangle to its 6 nodes)."""
        a = np.zeros(nn)
        np.add.at(a, self.tris.ravel(), np.repeat(self.area_t / 6, 6))
        return a

    def nodal_normals(self, nn):
        n = np.zeros((nn, 3))
        np.add.at(n, self.tris.ravel(), np.repeat(self.normal_t * self.area_t[:, None], 6, axis=0))
        ln = np.linalg.norm(n, axis=1)
        ok = ln > 0
        n[ok] /= ln[ok, None]
        return n
