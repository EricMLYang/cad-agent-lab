"""照片、截圖、掃描檔上畫的紅筆：先認出是哪一張圖、歪了多少，再把每一筆換回圖紙上的位置（mm）。marks.py 會用，不用自己跑。

做法：把每張圖畫出來，跟照片各找幾千個特徵點（字、角落），對得起來的點夠多才算認出來。所以斜著拍、只截一塊、縮放過都可以。
紅筆是「有顏色、我們的圖上這裡又沒有」的地方。圈、劃掉、箭頭看形狀；寫的字認不出來，切一張小圖留給看圖的人或模型讀。
只用 numpy、scipy 和 pillow，不另外裝電腦視覺的套件；照片不會離開這台電腦。"""

import hashlib, io, math, subprocess, sys, tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage as nd

sys.path.insert(0, str(Path(__file__).resolve().parent))

DPI = 150  # 拿來比對的那一份，一吋幾點
LONG = 2400  # 照片長邊縮到這麼多點再比
MOST = 9000  # 一張圖留幾個特徵點
VERSION = 3


# ---- 讀進來 ----
def load(f):
    """照片或截圖。手機的 HEIC 用 Mac 內建的程式轉。"""
    f = Path(f)
    if f.suffix.lower() in (".heic", ".heif"):
        from marks import Lost

        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "a.jpg"
            try:
                subprocess.run(
                    ["sips", "-s", "format", "jpeg", str(f), "--out", str(out)], capture_output=True, check=True
                )
            except (FileNotFoundError, subprocess.CalledProcessError):
                raise Lost(f"{f.name} 是 iPhone 的 HEIC，這台電腦讀不了。存成 JPG 再給") from None
            im = Image.open(out)
            im.load()
    else:
        im = Image.open(f)
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
    return im.convert("RGB")


def page(f, n, dpi=110):
    """PDF 的一頁變成圖。沒有 pdftoppm 就回傳 None。註解不畫，免得把註解當成筆跡。"""
    try:
        q = subprocess.run(
            ["pdftoppm", "-r", str(dpi), "-f", str(n + 1), "-l", str(n + 1), "-hide-annotations", str(f)],
            capture_output=True,
            check=True,
        ).stdout
        return Image.open(io.BytesIO(q)).convert("RGB")
    except (FileNotFoundError, subprocess.CalledProcessError, OSError):
        return None


# ---- 特徵點（SIFT 的做法） ----
def even(x, y, score, most, shape, n=14):
    """每一塊都留一些，不要全部擠在字多的地方：只截一小塊的時候，那一塊也要有點可以對。"""
    if len(x) <= most:
        return np.arange(len(x))
    c = np.minimum(y * n / shape[0], n - 1).astype(int) * n + np.minimum(x * n / shape[1], n - 1).astype(int)
    o = np.lexsort((-score, c))
    first = np.r_[True, np.diff(c[o]) != 0]
    rank = np.arange(len(o)) - np.maximum.accumulate(np.where(first, np.arange(len(o)), 0))
    return o[np.argsort(rank, kind="stable")[:most]]


def points(g, most=MOST):
    """灰階圖（紙 0、墨 1）→ (x, y, 大小, 方向)、描述。"""
    out, desc = [], []
    base, step = g.astype(np.float32), 1.0
    k = 2 ** (1 / 3)
    while min(base.shape) > 40:
        G = [nd.gaussian_filter(base, 1.6)]
        for i in range(1, 6):
            a, b = 1.6 * k ** (i - 1), 1.6 * k**i
            G.append(nd.gaussian_filter(G[-1], math.sqrt(b * b - a * a)))
        D = np.stack([b - a for a, b in zip(G, G[1:])])
        A = np.abs(D)
        top = (nd.maximum_filter(D, 3) == D) & (D > 0) | (nd.minimum_filter(D, 3) == D) & (D < 0)
        L, Y, X = np.nonzero(top[1:4] & (A[1:4] > 0.012))
        L += 1
        h, w = base.shape
        ok = (X > 8) & (Y > 8) & (X < w - 9) & (Y < h - 9)
        L, Y, X = L[ok], Y[ok], X[ok]
        d = D[L, Y, X]
        xx, yy = D[L, Y, X + 1] + D[L, Y, X - 1] - 2 * d, D[L, Y + 1, X] + D[L, Y - 1, X] - 2 * d
        xy = (D[L, Y + 1, X + 1] - D[L, Y + 1, X - 1] - D[L, Y - 1, X + 1] + D[L, Y - 1, X - 1]) / 4
        det, tr = xx * yy - xy * xy, xx + yy
        ok = (det > 0) & (tr * tr / np.maximum(det, 1e-12) < 12)  # 線的中間不算，沿著線滑動都一樣
        L, Y, X, d = L[ok], Y[ok], X[ok], np.abs(d[ok])
        i = even(X, Y, d, most, (h, w))
        L, Y, X, d = L[i], Y[i], X[i], d[i]
        for l in (1, 2, 3):
            i = L == l
            if i.any():
                a, v = describe(G[l], X[i], Y[i], 1.6 * k**l)
                out.append(
                    np.c_[X[i][a[0]] * step, Y[i][a[0]] * step, np.full(len(a[0]), 1.6 * k**l * step), a[1], d[i][a[0]]]
                )
                desc.append(v)
        base, step = G[3][::2, ::2], step * 2
    if not out:
        return np.zeros((0, 4), np.float32), np.zeros((0, 128), np.float32)
    P, V = np.concatenate(out), np.concatenate(desc)
    i = even(P[:, 0], P[:, 1], P[:, 4] * np.sqrt(P[:, 2]), most, g.shape)  # 大的特徵比較不會重複，多留一點
    return P[i, :4].astype(np.float32), V[i].astype(np.float32)


def describe(G, X, Y, s):
    """每一點周圍的方向分布。回傳 ((第幾點, 角度), 128 個數)。同一點可能有兩個主要方向。"""
    gy, gx = np.gradient(G)
    M, A = np.hypot(gx, gy), np.arctan2(gy, gx)
    h, w = G.shape
    r = int(round(4.5 * s))
    v, u = np.mgrid[-r : r + 1, -r : r + 1]
    keep = u * u + v * v <= r * r
    u, v = u[keep], v[keep]
    W = np.exp(-(u * u + v * v) / (2 * (1.5 * s) ** 2))
    x, y = np.clip(X[:, None] + u, 0, w - 1), np.clip(Y[:, None] + v, 0, h - 1)
    b = np.floor((A[y, x] / (2 * np.pi) % 1) * 36).astype(int) % 36
    H = np.bincount((np.arange(len(X))[:, None] * 36 + b).ravel(), (M[y, x] * W).ravel(), len(X) * 36).reshape(-1, 36)
    for _ in range(2):
        H = (np.roll(H, 1, 1) + H + np.roll(H, -1, 1)) / 3
    P = (H > np.roll(H, 1, 1)) & (H >= np.roll(H, -1, 1)) & (H > 0.8 * H.max(1, keepdims=True))
    i, j = np.nonzero(P)
    a, c, e = H[i, (j - 1) % 36], H[i, j], H[i, (j + 1) % 36]
    T = (j + 0.5 + 0.5 * (a - e) / np.where(np.abs(a - 2 * c + e) < 1e-12, 1, a - 2 * c + e)) * 2 * np.pi / 36
    q = (np.arange(16) - 7.5) / 4  # 4×4 格，每格 3 倍大小
    v, u = np.meshgrid(q, q, indexing="ij")
    u, v = u.ravel(), v.ravel()
    c, n = np.cos(T)[:, None], np.sin(T)[:, None]
    x = np.clip(np.rint(X[i][:, None] + 3 * s * (c * u - n * v)).astype(int), 0, w - 1)
    y = np.clip(np.rint(Y[i][:, None] + 3 * s * (n * u + c * v)).astype(int), 0, h - 1)
    m = M[y, x] * np.exp(-(u * u + v * v) / 8)
    t = ((A[y, x] - T[:, None]) / (2 * np.pi) % 1) * 8
    t0 = np.floor(t).astype(int)
    ft = t - t0
    cu, cv = u + 1.5, v + 1.5
    u0, v0 = np.floor(cu).astype(int), np.floor(cv).astype(int)
    V = np.zeros(len(i) * 128)
    row = np.arange(len(i))[:, None] * 128
    for du in (0, 1):
        for dv in (0, 1):
            a, b = u0 + du, v0 + dv
            ok = (a >= 0) & (a < 4) & (b >= 0) & (b < 4)
            wt = np.where(du, cu - u0, 1 - cu + u0) * np.where(dv, cv - v0, 1 - cv + v0)
            for dt in (0, 1):
                idx = row + ((np.clip(b, 0, 3) * 4 + np.clip(a, 0, 3)) * 8)[None] + (t0 + dt) % 8
                V += np.bincount(idx.ravel(), (m * wt * ok * (ft if dt else 1 - ft)).ravel(), len(V))
    V = V.reshape(-1, 128)
    V /= np.maximum(np.linalg.norm(V, axis=1, keepdims=True), 1e-9)
    V = np.minimum(V, 0.2)
    V = np.sqrt(V / np.maximum(V.sum(1, keepdims=True), 1e-9))
    return (i, T), V


# ---- 照片先弄乾淨 ----
def flat(im):
    """每個地方的紙都變成白的：陰影、偏黃去掉。回傳 0～1 的 RGB。"""
    a = np.asarray(im, np.float32) / 255
    k = max(8, min(a.shape[:2]) // 40)
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    if h < k or w < k:
        return a
    b = a[:h, :w].reshape(h // k, k, w // k, k, 3).transpose(0, 2, 1, 3, 4).reshape(h // k, w // k, -1, 3)
    white = np.percentile(b, 88, axis=2)  # 每一小塊裡亮的那一邊就是紙
    white = nd.median_filter(white, (5, 5, 1))
    white = nd.zoom(white, (a.shape[0] / white.shape[0], a.shape[1] / white.shape[1], 1), order=1)
    white = np.maximum(white[: a.shape[0], : a.shape[1]], 0.15)
    return np.clip(a[: white.shape[0], : white.shape[1]] / white, 0, 1)


ink = lambda a: 1 - a.min(2)  # 有顏色的線也算墨


# ---- 我們的圖 ----
def _draw(job):
    """畫幾張圖、找特徵點。在別的程序裡跑。"""
    path, names = job
    import preview
    import matplotlib.pyplot as plt
    from ezdxf_fix import small

    doc, _ = preview.ready(path)
    out = []
    for n in names:
        fig = preview.draw(doc, n)
        w, h = fig.get_size_inches() * 25.4
        dpi = min(DPI, 3000 / max(w, h) * 25.4)
        fig.set_dpi(dpi)
        fig.canvas.draw()
        a = np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy()
        plt.close(fig)
        P, V = points(ink(a.astype(np.float32) / 255))
        raw = io.BytesIO()
        small(Image.fromarray(a)).save(raw, "PNG")
        out.append((n, float(w), float(h), a.shape[1] / w, raw.getvalue(), P, np.rint(V * 255).astype(np.uint8)))
    return out


_OURS = {}


def ours(R, names):
    """這幾張圖畫出來的樣子和特徵點，畫過的留在 .cache/。{圖名: (寬mm, 高mm, 一mm幾點, 圖, 點, 描述)}"""
    import pages
    from index import CACHE
    from records import spread

    path = R.I.path
    raw = Path(path).read_bytes()
    full = [p["name"] for p in pages.find(path)]
    real = {}
    for n in names:
        sh = next(s for s in R.sheets if s["name"] == n)
        real[n] = n if sh["space"] != "Model" else next((f for f in full if f == n or f.startswith(n + " ")), n)
    sha = hashlib.sha1(raw).hexdigest()
    key = lambda n: hashlib.sha1(f"{sha}|{n}|{DPI}|{VERSION}".encode()).hexdigest()[:20]
    got, todo = {}, []
    for n in names:
        f = CACHE / f"{key(n)}.see"
        if (k := (sha, n)) in _OURS:
            got[n] = _OURS[k]
        elif f.is_file():
            try:
                z = np.load(io.BytesIO(f.read_bytes()), allow_pickle=False)
                got[n] = _OURS[k] = _open(z["size"], z["png"].tobytes(), z["P"], z["V"])
            except (OSError, ValueError, KeyError):
                todo.append(n)
        else:
            todo.append(n)
    if todo:
        import os

        m = max(1, min(len(todo), (os.cpu_count() or 4) - 3, max(1, int(60e6 / max(1, len(raw))))))
        jobs = [(path, [real[n] for n in todo[i::m]]) for i in range(m)]
        back = {v: k for k, v in real.items()}
        for L in spread(_draw, jobs):
            for rn, w, h, k, png, P, V in L:
                n = back[rn]
                got[n] = _OURS[sha, n] = _open((w, h, k), png, P, V)
                b = io.BytesIO()
                np.savez(b, size=np.array([w, h, k]), png=np.frombuffer(png, np.uint8), P=P, V=V)
                CACHE.mkdir(parents=True, exist_ok=True)
                t = CACHE / f"{key(n)}.{os.getpid()}.tmp"
                t.write_bytes(b.getvalue())
                t.replace(CACHE / f"{key(n)}.see")
    return got


def _open(size, png, P, V):
    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    return (*map(float, size), a, P, V.astype(np.float32) / 255)


# ---- 對起來 ----
def pairs(P, V, Q, U):
    """兩邊互相都是對方最像的，而且比第二像的明顯好。"""
    if len(P) < 4 or len(Q) < 4:
        return np.zeros((0, 2), int)
    top, own, out = np.full(len(U), -1.0, np.float32), np.zeros(len(U), int), []
    for c in range(0, len(V), 1000):
        S = V[c : c + 1000] @ U.T
        m = S.argmax(0)
        v = S[m, np.arange(len(U))]
        own[v > top], top = (m + c)[v > top], np.maximum(v, top)
        K = np.argpartition(-S, min(7, S.shape[1] - 1), 1)[:, :8]
        s = np.take_along_axis(S, K, 1)
        o = np.argsort(-s, 1)
        K, s = np.take_along_axis(K, o, 1), np.take_along_axis(s, o, 1)
        # 第二像的要在別的地方，不然同一個字的兩個大小會互相抵消
        far = np.hypot(Q[K, 0] - Q[K[:, :1], 0], Q[K, 1] - Q[K[:, :1], 1]) > 12
        b = np.where(far.any(1), s[np.arange(len(s)), far.argmax(1)], s[:, -1])
        out.append((K[:, 0], s[:, 0], b))
    j, a, b = (np.concatenate(q) for q in zip(*out))
    i = np.arange(len(P))
    ok = (own[j] == i) & (2 - 2 * a < 0.86**2 * (2 - 2 * b))
    return np.c_[i[ok], j[ok]]


def homography(A, B, w=None):
    """A → B 的投影轉換。點先縮到差不多大，算起來才穩。"""

    def norm(X):
        c = X.mean(0)
        s = math.sqrt(2) / max(1e-9, np.hypot(*(X - c).T).mean())
        return np.array([[s, 0, -s * c[0]], [0, s, -s * c[1]], [0, 0, 1]])

    Ta, Tb = norm(A), norm(B)
    a, b = at(Ta, A), at(Tb, B)
    w = np.ones(len(A)) if w is None else w
    o, z = np.ones(len(a)), np.zeros(len(a))
    M = np.r_[
        np.c_[a, o, z, z, z, -b[:, 0] * a[:, 0], -b[:, 0] * a[:, 1], -b[:, 0]] * w[:, None],
        np.c_[z, z, z, a, o, -b[:, 1] * a[:, 0], -b[:, 1] * a[:, 1], -b[:, 1]] * w[:, None],
    ]
    H = np.linalg.svd(M, full_matrices=False)[2][-1].reshape(3, 3)
    H = np.linalg.inv(Tb) @ H @ Ta
    return H / H[2, 2]


def similar(A, B):
    """只有平移、旋轉、縮放。"""
    a, b = A - A.mean(0), B - B.mean(0)
    n = (a * a).sum()
    c, s = (a * b).sum() / n, (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() / n
    M = np.array([[c, -s], [s, c]])
    return np.r_[np.c_[M, B.mean(0) - M @ A.mean(0)], [[0, 0, 1]]]


def at(M, p):
    p = np.asarray(p, float).reshape(-1, 2)
    q = np.c_[p, np.ones(len(p))] @ np.asarray(M).T
    return q[:, :2] / q[:, 2:]


def agree(P, Q, I, size):
    """一對特徵就能猜出整張怎麼擺；拿每一對都猜一次，看最多有幾對同意，再慢慢收緊。回傳 (H, 同意的)。"""
    if len(I) < 6:
        return None, I[:0]
    a, b = P[I[:, 0]], Q[I[:, 1]]
    s, t = b[:, 2] / a[:, 2], b[:, 3] - a[:, 3]
    c, n = s * np.cos(t), s * np.sin(t)
    tol = 0.04 * size
    best, own = 0, None
    for i in range(min(len(I), 1500)):
        x = c[i] * (a[:, 0] - a[i, 0]) - n[i] * (a[:, 1] - a[i, 1]) + b[i, 0]
        y = n[i] * (a[:, 0] - a[i, 0]) + c[i] * (a[:, 1] - a[i, 1]) + b[i, 1]
        g = np.hypot(x - b[:, 0], y - b[:, 1])
        g = g < np.maximum(tol, 0.12 * np.hypot(b[:, 0] - b[i, 0], b[:, 1] - b[i, 1]))  # 斜著拍，越遠差越多
        g &= np.abs(np.log(s / s[i])) < 0.7
        if g.sum() > best:
            best, own = int(g.sum()), g
    if best < 6:
        return None, I[:0]
    H = similar(a[own, :2], b[own, :2])
    for r in (0.06, 0.04, 0.025, 0.015, 0.01, 0.006, 0.004, 0.004, 0.003):
        e = np.hypot(*(at(H, a[:, :2]) - b[:, :2]).T)
        g = e < r * size
        if g.sum() < 6:
            break
        own = g
        spread_ = np.ptp(b[own, :2], 0)
        H = (
            homography(a[own, :2], b[own, :2])
            if g.sum() >= 10 and min(spread_) > 0.05 * size
            else similar(a[own, :2], b[own, :2])
        )
        if not np.isfinite(H).all():
            return None, I[:0]
    return H, I[own]


def which(im, R, sheets=None, least=16):
    """這張照片是哪一張圖。回傳 (圖名, 照片的點→圖紙 mm, {"n","mm","of"})，認不出來回傳 None。"""
    names = [s["name"] if isinstance(s, dict) else s for s in (sheets or R.sheets)]
    if not names:
        return None
    z = min(1.0, LONG / max(im.size))
    g = (
        im.resize((max(1, round(im.size[0] * z)), max(1, round(im.size[1] * z))), Image.Resampling.LANCZOS)
        if z < 1
        else im
    )
    a = flat(g)
    P, V = points(ink(a), 6000)
    O = ours(R, names)
    best = []
    for n in names:
        w, h, k, _, Q, U = O[n]
        H, I = agree(P, Q, pairs(P, V, Q, U), max(w, h) * k)
        if H is None:
            continue
        e = np.hypot(*(at(H, P[I[:, 0], :2]) - Q[I[:, 1], :2]).T) / k
        best.append((len({(round(x / 6), round(y / 6)) for x, y in Q[I[:, 1], :2]}), n, H, float(np.median(e))))
    best.sort(key=lambda q: -q[0])
    if not best or best[0][0] < least:
        return None
    if len(best) > 1 and best[1][0] > 0.75 * best[0][0]:  # 兩張一樣像，多半只拍到圖框
        return None
    n, name, H, e = best[0]
    w, h, k, *_ = O[name]
    M = np.array([[1 / k, 0, 0], [0, -1 / k, h], [0, 0, 1]]) @ H @ np.diag([z, z, 1])  # 照片的點 → 我們的點 → mm
    return name, M / M[2, 2], {"n": n, "mm": round(e, 2), "of": len(P)}


# ---- 紅筆 ----
def pen(im, R, name, M, k=4):
    """有顏色、我們的圖上這裡又沒有的地方。回傳圖紙大小的遮罩（一 mm 有 k 點）。"""
    w, h, r, a, *_ = ours(R, [name])[name]
    W, H = int(w * k), int(h * k)
    X, Y = np.meshgrid((np.arange(W) + 0.5) / k, h - (np.arange(H) + 0.5) / k)
    p = at(np.linalg.inv(M), np.c_[X.ravel(), Y.ravel()])
    src = flat(im)
    big = np.hypot(*(at(M, [[0, 0], [1, 0]])[1] - at(M, [[0, 0], [1, 0]])[0]))  # 照片一點是幾 mm
    if (s := 0.35 / k / big) > 0.8:  # 照片比較細，先糊一點再取，細的筆畫才不會斷
        src = nd.gaussian_filter(src, (s, s, 0))
    c = [p[:, 1].reshape(H, W), p[:, 0].reshape(H, W)]
    S = np.stack([nd.map_coordinates(src[:, :, i], c, order=1, cval=1, prefilter=False) for i in range(3)], 2)
    raw = S.max(2) - S.min(2) > 0.28
    # 我們自己有顏色的線不算：差不多的顏色、差不到 0.7 mm 的地方。照片的顏色會偏，所以前後各讓 45 度
    o = a.astype(np.float32) / 255
    y, x = np.clip(((h - Y) * r).astype(int), 0, a.shape[0] - 1), np.clip((X * r).astype(int), 0, a.shape[1] - 1)
    own, tint, mine = o.max(2) - o.min(2) > 0.2, hue(o), np.zeros((H, W), np.int64)
    for i in np.unique(tint[own]):
        mine |= nd.binary_dilation(own & (tint == i), iterations=max(1, round(0.7 * r)))[y, x].astype(np.int64) << int(
            i
        )
    near = np.array([sum(1 << ((i + d) % 24) for d in range(-3, 4)) for i in range(24)])
    m = raw & (mine & near[hue(S)] == 0)
    L, n = nd.label(m, np.ones((3, 3)))
    if n:
        m &= np.r_[0, nd.sum_labels(m, L, np.arange(1, n + 1))][L] >= 1.2 * k * k * 0.5  # 細碎的不是筆跡
    m = nd.binary_dilation(
        m, np.ones((3, 3)), iterations=round(2.2 * k), mask=raw | m
    )  # 紅筆跨過我們的紅線，剛剛被切斷的接回來
    e = k  # 紙邊的桌子不算
    m[:e] = m[-e:] = False
    m[:, :e] = m[:, -e:] = False
    return m


def hue(a):
    """顏色是哪一種，分 24 格，一格 15 度。"""
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return (np.floor(np.arctan2(math.sqrt(3) * (g - b), 2 * r - g - b) / (2 * np.pi) * 24).astype(int)) % 24


def shapes(m, S, k=4):
    """一筆一筆分開：圈起來的、劃掉的、箭頭、寫的字。S 是那張圖的 marks.Sheet。坐標是圖紙 mm。"""
    h = m.shape[0] / k
    L, n = nd.label(nd.binary_dilation(m, iterations=2), np.ones((3, 3)))
    out, words = [], []
    mm = lambda y, x: [round(float(x) / k, 2), round(h - float(y) / k, 2)]
    text = S.box[[i for i, (r, _) in enumerate(S.rows) if r["text"]]] if len(S.box) else np.zeros((0, 4))

    def inside(b):
        return bool(len(S.box)) and bool(
            (
                (S.box[:, 0] < b[2])
                & (S.box[:, 2] > b[0])
                & (S.box[:, 1] < b[3])
                & (S.box[:, 3] > b[1])
                & (S.box[:, 2] - S.box[:, 0] < 3 * (b[2] - b[0]))
            ).any()
        )

    def ring(q, b, least=27):
        """繞了一圈的點，照方向排；不是一圈就是空的。沒有接起來、中間斷一點也算。"""
        Y, X = np.nonzero(q)
        H, W = q.shape
        ex, ey = (X - W / 2) / (W / 2), (Y - H / 2) / (H / 2)
        out_, way = np.hypot(ex, ey) > 0.6, ((np.arctan2(ey, ex) / (2 * np.pi) % 1) * 36).astype(int) % 36
        if (
            min(W, H) / k < 5
            or out_.mean() < 0.85
            or len(set(way[out_].tolist())) < least
            or not (max(W, H) / k > 14 or inside(b))
        ):
            return []
        return [(Y[j].mean(), X[j].mean()) for d in range(36) if len(j := np.nonzero(out_ & (way == d))[0])]

    # 一個圈斷成兩三截：離得近的合起來看，繞得成一圈就當一筆
    far, _ = nd.label(nd.binary_dilation(m, iterations=round(1.6 * k)), np.ones((3, 3)))
    for sl in nd.find_objects(far):
        ids = [i for i in np.unique(L[sl]) if i]
        cut = {i: s for i, s in enumerate(nd.find_objects(L), 1) if i in ids}
        big = sorted(ids, key=lambda i: -((cut[i][0].stop - cut[i][0].start) + (cut[i][1].stop - cut[i][1].start)))[:4]
        one = lambda I: (
            slice(min(cut[i][0].start for i in I), max(cut[i][0].stop for i in I)),
            slice(min(cut[i][1].start for i in I), max(cut[i][1].stop for i in I)),
        )
        for t in range(2, len(big) + 1):
            s = one(big[:t])
            b = [s[1].start / k, h - s[0].stop / k, s[1].stop / k, h - s[0].start / k]
            if ring(np.isin(L[s], big[:t]) & m[s], b):
                L[np.isin(L, big[1:t])] = big[0]
                break

    for i, sl in enumerate(nd.find_objects(L), 1):
        if sl is None:
            continue
        q = (L[sl] == i) & m[sl]
        if q.sum() < 0.8 * k * k:  # 不到一平方公釐，是雜點
            continue
        y0, x0 = sl[0].start, sl[1].start
        H, W = q.shape
        b = [x0 / k, h - (y0 + H) / k, (x0 + W) / k, h - y0 / k]
        big = max(W, H) / k
        if V := ring(q, b):
            out.append({"area": [mm(y0 + y, x0 + x) for y, x in V]})
            continue
        Y, X = np.nonzero(q)
        P = np.c_[X + x0, Y + y0] / k
        c = P.mean(0)
        _, sv, vt = np.linalg.svd(P - c, full_matrices=False)
        u = (P - c) @ vt[0]
        v = (P - c) @ vt[1]
        n = np.ptp(u)
        mid = np.abs(u - u.min() - n / 2) < 0.3 * n
        if n > 6 and np.ptp(v[mid]) < max(1.6, 0.12 * n):
            ends = [np.ptp(v[u < u.min() + min(4, 0.3 * n)]), np.ptp(v[u > u.max() - min(4, 0.3 * n)])]
            body = max(0.4, np.ptp(v[mid]))
            p0, p1 = c + vt[0] * u.min(), c + vt[0] * u.max()
            V = [[round(p[0], 2), round(h - p[1], 2)] for p in (p0, p1)]
            s = {"line": V}
            j = int(ends[1] > ends[0])
            if ends[j] > 1.7 * body and ends[j] > 1.6 and ends[j] > 1.5 * ends[1 - j]:
                s["tip"] = V[j]
            else:
                s["strike"] = True
            out.append(s)
            continue
        over = [t for t in text if t[0] < b[2] and t[2] > b[0] and t[1] < b[3] and t[3] > b[1]]
        cover = max(
            (
                max(0, min(t[2], b[2]) - max(t[0], b[0]))
                * max(0, min(t[3], b[3]) - max(t[1], b[1]))
                / max(1e-6, (t[2] - t[0]) * (t[3] - t[1]))
                for t in over
            ),
            default=0,
        )
        if cover > 0.6 and big > 4:  # 整個塗掉、打叉
            out.append({"area": [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]], "strike": True})
            continue
        words.append(b)
    # 「1.20」的 1 也是直直一筆：短短的、沒有劃過圖上的字、旁邊就是別的筆跡，那是字，不是刪除線
    for t in [t for t in out if t.get("strike") and t.get("line")]:
        (xa, ya), (xb, yb) = t["line"]
        b = [min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)]
        tall = b[3] - b[1]
        beside = lambda w: (
            max(b[0], w[0]) - min(b[2], w[2]) < 0.9 * tall and min(b[3], w[3]) - max(b[1], w[1]) > -0.3 * tall
        )
        if 2 < tall < 16 and b[2] - b[0] < 0.6 * tall and not _over(text, t["line"]) and any(beside(w) for w in words):
            out.remove(t)
            words.append(b)
    # 寫的字：靠在一起的算同一句
    W = [list(b) for b in words]
    go = True
    while go:
        go = False
        for i in range(len(W)):
            for j in range(i + 1, len(W)):
                a, b = W[i], W[j]
                t = max(4.0, 0.9 * min(a[3] - a[1], b[3] - b[1]))
                if max(a[0], b[0]) - min(a[2], b[2]) < 1.4 * t and max(a[1], b[1]) - min(a[3], b[3]) < 0.8 * t:
                    W[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del W[j]
                    go = True
                    break
            if go:
                break
    W = [b for b in W if max(b[2] - b[0], b[3] - b[1]) > 2]
    for s in out:  # 沒有箭頭的線，一頭在寫的字旁邊、沒有劃過字：是牽出來的線
        if s.get("line") and s.get("strike") and W:
            near = lambda p: min(
                math.hypot(max(0, b[0] - p[0], p[0] - b[2]), max(0, b[1] - p[1], p[1] - b[3])) for b in W
            )
            d = [near(p) for p in s["line"]]
            if min(d) < 6 and max(d) > 8 and not _over(text, s["line"]):
                s["tip"] = s["line"][int(d[1] > d[0])]
                s.pop("strike")
    return out, W


def _over(text, line):
    import shapely

    L = shapely.LineString(line)
    return any(L.intersection(shapely.box(*b)).length > 0.4 * max(b[2] - b[0], b[3] - b[1]) for b in text)


def crop(im, M, b, pad=8, px=900):
    """照片上這一塊，照圖紙的方向擺正，給人或模型看上面寫什麼。"""
    b = [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad]
    I = np.linalg.inv(M)
    q = at(I, [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]])
    own = max(np.hypot(*(q[1] - q[0])) / (b[2] - b[0]), np.hypot(*(q[3] - q[0])) / (b[3] - b[1]))  # 照片一 mm 有幾點
    k = min(own, px / max(b[2] - b[0], b[3] - b[1]))
    k = max(k, min(6, 500 / max(b[2] - b[0], b[3] - b[1])))
    W, H = max(8, int((b[2] - b[0]) * k)), max(8, int((b[3] - b[1]) * k))
    T = I @ np.array([[1 / k, 0, b[0]], [0, -1 / k, b[3]], [0, 0, 1]])
    T = T / T[2, 2]
    return im.transform(
        (W, H), Image.Transform.PERSPECTIVE, T.ravel()[:8].tolist(), Image.Resampling.BICUBIC, fillcolor="white"
    )


def read(im, R, want=None, pair=None):
    """一張照片：是哪一張圖、對得多準、上面畫了什麼。marks 的每一筆已經配好字，"pic" 是切下來的小圖。"""
    from marks import gather, sheet
    from pages import short

    names = [want] if want else [s["name"] for s in R.sheets]
    if pair:
        got = by_hand(im, R, want, pair)
    else:
        got = which(im, R, names, 10 if want else 16)
    if not got:
        return {
            "sheet": None,
            "why": f"跟{short(want) if want else '每一張圖'}都對不起來，可能拍得太斜、太糊，或不是這套圖",
            "fit": None,
            "marks": [],
        }
    name, M, fit = got
    S = sheet(R, name)
    F, W = shapes(pen(im, R, name, M), S)
    L = gather(F, [{"box": b, "say": ""} for b in W])
    for q in L:
        P = np.array(
            [
                *q.get("area", []),
                *q.get("line", []),
                *([q["point"]] if q.get("point") else []),
                *[p for b in q.get("wrote", []) for p in (b[:2], b[2:])],
            ]
        )
        q["pic"] = crop(im, M, [*P.min(0), *P.max(0)])
        q["read"] = bool(q.get("wrote"))
    return {"sheet": name, "why": "", "fit": fit, "marks": L}


def by_hand(im, R, name, pair):
    """人或模型給的共同點：[((照片 x, y), (圖紙 x, y))]。兩點就能擺，四點以上可以修斜。"""
    A, B = np.array([p[0] for p in pair], float), np.array([p[1] for p in pair], float)
    f = np.array([1, -1])  # 照片的 y 往下，圖紙往上
    H = homography(A * f, B) if len(A) >= 4 else similar(A * f, B)
    M = H @ np.diag([1, -1, 1])
    e = np.hypot(*(at(M, A) - B).T)
    return name, M / M[2, 2], {"n": len(A), "mm": round(float(np.median(e)), 2), "of": len(A), "hand": True}
