"""วาดภาพบอร์ดพร้อมกรอบเลขข้อ"""
import shapely
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import PathCollection
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.path import Path as MplPath

COPPER = {'bottom': '#3b6ea5', 'top': '#c8843c'}


def _path(polygon):
    rings = [polygon.exterior, *polygon.interiors]
    return MplPath.make_compound_path(*[MplPath(shapely.get_coordinates(r), closed=True) for r in rings])


def draw(board, report, out_png):
    x1, y1, x2, y2 = shapely.total_bounds([p.shape for p in board.pieces])
    if board.outline is not None:
        x1, y1, x2, y2 = board.outline.bounds
    w, h = x2 - x1, y2 - y1
    scale = 12 / max(w, h)
    fig = Figure(figsize=(max(w * scale, 2), max(h * scale, 2)), facecolor='#10241b')
    FigureCanvasAgg(fig)
    ax = fig.add_axes((0.02, 0.02, 0.96, 0.96))
    for layer in ('bottom', 'top'):
        paths = [_path(p.shape) for p in board.pieces if p.layer == layer]
        ax.add_collection(PathCollection(paths, facecolor=COPPER[layer], edgecolor='none', alpha=0.75))
    ax.add_collection(PathCollection(
        [MplPath(shapely.get_coordinates(hole.shape.exterior), closed=True) for hole in board.holes],
        facecolor='#10241b', edgecolor='white', linewidth=0.4))
    if board.outline is not None:
        for line in board.outline.geoms:
            ax.plot(*line.xy, color='#f2e85c', linewidth=1)
    for n, issue in enumerate(report.issues, 1):
        for bx1, by1, bx2, by2 in issue.boxes:
            ax.add_patch(Rectangle((bx1, by1), bx2 - bx1, by2 - by1, fill=False, edgecolor='#ff3b3b', linewidth=1.6))
            ax.text(bx1, by2, str(n), color='white', fontsize=9, va='bottom',
                    bbox={'facecolor': '#ff3b3b', 'edgecolor': 'none', 'pad': 1})
    ax.set_xlim(x1 - w * 0.02, x2 + w * 0.02)
    ax.set_ylim(y1 - h * 0.02, y2 + h * 0.02)
    ax.set_aspect('equal')
    ax.axis('off')
    fig.savefig(out_png, dpi=130)
