"""ข้อมูลบอร์ดหลังอ่านจาก Gerber หน่วยเป็น mm ทั้งหมด"""
from collections import Counter
from dataclasses import dataclass, field

from shapely import STRtree
from shapely.geometry import Point

TOUCH = 1e-3  # ทองแดงห่างกันไม่เกินนี้ (mm) ถือว่าแตะกัน เผื่อความคลาดเคลื่อนจากการปัดเศษ


@dataclass
class Piece:
    """ทองแดงหนึ่งชิ้น"""
    layer: str            # 'top' หรือ 'bottom'
    kind: str             # 'trace', 'pad' หรือ 'region'
    shape: object         # shapely Polygon/MultiPolygon
    net: str | None = None
    pins: tuple = ()      # เช่น ('U1.3',)
    width: float | None = None   # เฉพาะ trace
    center: object = None        # เส้นกึ่งกลาง เฉพาะ trace
    group: int = -1
    src: tuple | None = None     # (ชื่อไฟล์ในชุด Gerber, ลำดับคำสั่งวาด) ใช้ตอนแก้ไฟล์


@dataclass
class Hole:
    shape: object
    diameter: float
    plated: bool
    groups: set = field(default_factory=set)


class Board:
    def __init__(self, pieces, holes, outline=None, copper_layers=2, has_drill=True):
        self.pieces, self.holes = pieces, holes
        self.outline = outline  # เส้นขอบบอร์ด หรือ None ถ้าไม่มีไฟล์
        self.copper_layers = copper_layers
        self.has_drill = has_drill
        self.net_pins = {}  # {ชื่อเส้น: [Pin]} มีเมื่อใส่ไฟล์ต้นฉบับ
        self.part_boxes = {}  # {ref: (x1, y1, x2, y2)} มีเมื่อใส่ไฟล์ต้นฉบับ
        self._connect()

    def _connect(self):
        """จัดกลุ่มทองแดงที่ต่อถึงกัน ทั้งที่แตะกันในชั้นเดียวกันและผ่านรูชุบ"""
        parent = list(range(len(self.pieces)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for layer in ('top', 'bottom'):
            idx = [i for i, p in enumerate(self.pieces) if p.layer == layer]
            if idx:
                shapes = [self.pieces[i].shape for i in idx]
                for a, b in STRtree(shapes).query(shapes, 'dwithin', TOUCH).T:
                    parent[find(idx[a])] = find(idx[b])

        tree = STRtree([p.shape for p in self.pieces])
        touching = [tree.query(h.shape, 'intersects') for h in self.holes]
        for hole, hits in zip(self.holes, touching):
            if hole.plated:
                for i in hits[1:]:
                    parent[find(i)] = find(hits[0])
        for i, p in enumerate(self.pieces):
            p.group = find(i)
        for hole, hits in zip(self.holes, touching):
            hole.groups = {self.pieces[i].group for i in hits}

        names = {}
        for p in self.pieces:
            if p.net:
                names.setdefault(p.group, Counter())[p.net] += 1
        self.group_names = {g: c.most_common(1)[0][0] for g, c in names.items()}

    def net_of(self, piece):
        return self.group_names.get(piece.group)

    @property
    def net_names(self):
        return sorted(set(self.group_names.values()))

    def name_net_at(self, x, y, layer, name):
        """ตั้งชื่อเส้นตรงจุดที่คลิก คืน False ถ้าตรงนั้นไม่มีทองแดง"""
        for p in self.pieces:
            if p.layer == layer and p.shape.intersects(Point(x, y)):
                self.group_names[p.group] = name
                return True
        return False
