"""Read the PangeAI export_grid GeoTIFFs (EPSG:4326, float32, tiled, deflate, no predictor,
bands interleaved per pixel, band names in the GDAL metadata) without GDAL.

    g = Grid("data/raw/grids/hazards_50m.tif")
    g["flood_river"]          # 2D float32 array, NaN = outside the area
    g.lonlat(i, j)            # cell centre
"""
import re
import struct
import zlib

import numpy as np

TYPES = {3: ("H", 2), 4: ("I", 4), 12: ("d", 8), 2: ("s", 1)}


class Grid:
    def __init__(self, path):
        b = open(path, "rb").read()
        if b[:2] != b"II":
            raise ValueError("big-endian TIFF not supported")
        off = struct.unpack_from("<I", b, 4)[0]
        n = struct.unpack_from("<H", b, off)[0]
        tags = {}
        for k in range(n):
            tag, typ, cnt, val = struct.unpack_from("<HHII", b, off + 2 + 12 * k)
            fmt, size = TYPES.get(typ, ("B", 1))
            raw = b[val : val + size * cnt] if size * cnt > 4 else b[off + 2 + 12 * k + 8 : off + 2 + 12 * k + 8 + size * cnt]
            tags[tag] = raw.decode("latin-1").rstrip("\0") if typ == 2 else struct.unpack(f"<{cnt}{fmt}", raw)
        assert tags[259][0] == 8 and tags.get(317, (1,))[0] == 1, "expected deflate, no predictor"
        self.w, self.h, spp = tags[256][0], tags[257][0], tags[277][0]
        tw, th = tags[322][0], tags[323][0]
        self.scale = tags[33550][:2]
        self.tie = (tags[33922][3], tags[33922][4])
        names = dict((int(s), name) for s, name in re.findall(r'<Item name="DESCRIPTION" sample="(\d+)"[^>]*>([^<]+)</Item>', tags[42112]))
        self.bands = [names[i] for i in range(spp)]
        px = np.full((self.h, self.w, spp), np.nan, np.float32)
        across = -(-self.w // tw)
        for t, (o, c) in enumerate(zip(tags[324], tags[325])):
            tile = np.frombuffer(zlib.decompress(b[o : o + c]), "<f4").reshape(th, tw, spp)
            y0, x0 = (t // across) * th, (t % across) * tw
            hh, ww = min(th, self.h - y0), min(tw, self.w - x0)
            px[y0 : y0 + hh, x0 : x0 + ww] = tile[:hh, :ww]
        self.px = px

    def __getitem__(self, name):
        return self.px[:, :, self.bands.index(name)]

    def lonlat(self, i, j):
        return self.tie[0] + (i + 0.5) * self.scale[0], self.tie[1] - (j + 0.5) * self.scale[1]

    def cell_ha(self):
        """Cell area in hectares per row (cells shrink east-west with latitude)."""
        lat = self.tie[1] - (np.arange(self.h) + 0.5) * self.scale[1]
        m_lat = 111_320.0
        return (self.scale[0] * m_lat * np.cos(np.radians(lat))) * (self.scale[1] * m_lat) / 10_000.0
