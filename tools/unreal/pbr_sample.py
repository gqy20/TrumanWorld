"""Local GLB calibration cube with embedded base color and packed roughness/metallic."""

import json
import struct
import zlib


def texture(colors):
    def chunk(name, payload):
        return (
            struct.pack(">I", len(payload))
            + name
            + payload
            + struct.pack(">I", zlib.crc32(name + payload))
        )

    rows = b"".join(
        b"\0" + b"".join(colors[(x // 16 + y // 16) % 2] for x in range(64)) for y in range(64)
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def sample():
    binary = bytearray()
    views = []

    def add(data):
        views.append(dict(buffer=0, byteOffset=len(binary), byteLength=len(data)))
        binary.extend(data)
        binary.extend(bytes(-len(binary) % 4))
        return len(views) - 1

    positions = []
    normals = []
    uv = []
    indices = []
    for axis in range(3):
        for side in (-1, 1):
            start = len(positions) // 3
            indices.extend(start + i for i in (0, 1, 2, 0, 2, 3))
            for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                point = [side, side * (2 * u - 1), 2 * v - 1]
                normal = [side, 0, 0]
                positions.extend(point[-axis:] + point[:-axis])
                normals.extend(normal[-axis:] + normal[:-axis])
                uv.extend((u, v))
    accessors = []
    for values, width in ((positions, 3), (normals, 3), (uv, 2)):
        view = add(struct.pack(f"<{len(values)}f", *values))
        accessors.append(dict(bufferView=view, componentType=5126, count=24, type=f"VEC{width}"))
    accessors[0].update(min=[-1] * 3, max=[1] * 3)
    accessors.append(
        dict(
            bufferView=add(struct.pack("<36H", *indices)),
            componentType=5123,
            count=36,
            type="SCALAR",
        )
    )
    images = [
        dict(name=name, bufferView=add(texture(colors)), mimeType="image/png")
        for name, colors in (
            ("Enamel", (bytes((12, 122, 123)), bytes((252, 174, 68)))),
            ("Surface", (bytes((255, 210, 0)), bytes((255, 70, 190)))),
        )
    ]
    doc = dict(
        asset={"version": "2.0"},
        scene=0,
        scenes=[dict(nodes=[0])],
        nodes=[dict(mesh=0)],
        meshes=[
            dict(
                name="Swatch",
                primitives=[
                    dict(attributes=dict(POSITION=0, NORMAL=1, TEXCOORD_0=2), indices=3, material=0)
                ],
            )
        ],
        materials=[
            dict(
                name="Glaze",
                pbrMetallicRoughness=dict(
                    baseColorTexture=dict(index=0), metallicRoughnessTexture=dict(index=1)
                ),
            )
        ],
        images=images,
        textures=[dict(source=0), dict(source=1)],
        accessors=accessors,
        bufferViews=views,
        buffers=[dict(byteLength=len(binary))],
    )
    header = json.dumps(doc).encode()
    header += b" " * (-len(header) % 4)
    return (
        struct.pack("<4sIII4s", b"glTF", 2, 28 + len(header) + len(binary), len(header), b"JSON")
        + header
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )
