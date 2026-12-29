"""Only non-interlaced, 8-bit RGB/RGBA PNG files. Drop ancillary chunks."""

import asyncio
import re
import struct
import zlib
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, HTTPException, Response, UploadFile

from .config import cfg
from .core import Database, OptionalUser, Staff, User, limit, require, token

router = APIRouter(tags=["Media"])


def clean_png(raw: bytes) -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    require(raw.startswith(signature) and len(raw) <= 2000000, "PNG required", 422)
    offset = 8
    result = bytearray(signature)
    compressed = bytearray()
    expected = 0
    while offset + 12 <= len(raw):
        n, kind = struct.unpack(">I4s", raw[offset : offset + 8])
        chunk = raw[offset : offset + 12 + n]
        require(
            len(chunk) == n + 12
            and zlib.crc32(chunk[4:-4]) == int.from_bytes(chunk[-4:], "big"),
            "Bad PNG chunk",
            422,
        )
        data = chunk[8:-4]
        if offset == 8:
            require(kind == b"IHDR" and n == 13, "Missing header", 422)
            w, h, depth, color, compression, filt, interlace = struct.unpack(
                ">IIBBBBB", data
            )
            require(
                0 < w <= 2048
                and 0 < h <= 2048
                and depth == 8
                and color in (2, 6)
                and not (compression or filt or interlace),
                "Use 8-bit RGB or RGBA up to 2048 px",
                422,
            )
            stride = 1 + w * (3 if color == 2 else 4)
            expected = h * stride
        elif kind == b"IDAT":
            compressed.extend(data)
        elif kind == b"IEND":
            stream = zlib.decompressobj()
            try:
                pixels = stream.decompress(bytes(compressed), expected + 1)
            except zlib.error:
                raise HTTPException(422, "Corrupt PNG") from None
            require(
                not n
                and stream.eof
                and not stream.unused_data
                and len(pixels) == expected
                and max(pixels[::stride]) <= 4,
                "Invalid image",
                422,
            )
            return bytes(result + chunk)
        else:
            require(kind[:1].islower(), "Unsupported PNG chunk", 422)
            offset += len(chunk)
            continue
        result.extend(chunk)
        offset += len(chunk)
    raise HTTPException(422, "Incomplete image")


def s3():
    opts = (
        dict(
            endpoint_url=cfg.storage_url,
            aws_access_key_id="shopsphere",
            aws_secret_access_key=cfg.storage_password,
        )
        if cfg.storage_url
        else {}
    )
    return boto3.client("s3", **opts)


def store(data: bytes):
    image = clean_png(data)
    name = token() + ".png"
    if cfg.storage_url or cfg.mode == "production":
        try:
            s3().put_object(
                Bucket=cfg.bucket, Key=name, Body=image, ContentType="image/png"
            )
        except (ClientError, BotoCoreError):
            raise HTTPException(503, "Storage unavailable") from None
    else:
        Path("uploads").mkdir(exist_ok=True)
        Path("uploads", name).write_bytes(image)
    return "/media/" + name


def read(name: str):
    require(re.fullmatch(r"[\w-]{43}\.png", name))
    try:
        if cfg.storage_url or cfg.mode == "production":
            return s3().get_object(Bucket=cfg.bucket, Key=name)["Body"].read()
        return Path("uploads", name).read_bytes()
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("NoSuchKey", "404"):
            raise HTTPException(404, "Image unavailable") from None
        raise HTTPException(503, "Storage unavailable") from None
    except BotoCoreError:
        raise HTTPException(503, "Storage unavailable") from None
    except FileNotFoundError:
        raise HTTPException(404, "Image unavailable") from None


@router.get("/media/{name}")
async def image(name: str, db: Database, user: OptionalUser):
    # Unreferenced files and replaced profile photos must stop being accessible.
    path = "/api/v1/media/" + name
    if user.get("photo") != path:
        await db.get(
            """select 1 from images i join products p on p.id=i.product
            where i.path=:path and not p.archived limit 1""",
            path=path,
        )
    return Response(await asyncio.to_thread(read, name), media_type="image/png")


@router.post("/admin/products/{pid}/images")
async def upload(pid: int, file: UploadFile, user: Staff, db: Database):
    await limit(f"product-image:{user['id']}", 30)
    await db.get("select id from products where id=:p and not archived", p=pid)
    path = await asyncio.to_thread(store, await file.read(2000001))
    return await db.get(
        "insert into images(product,path) values(:p,:s) returning path",
        p=pid,
        s="/api/v1" + path,
    )


@router.post("/users/photo")
async def photo(file: UploadFile, user: User, db: Database):
    await limit(f"profile-photo:{user['id']}", 5)
    path = await asyncio.to_thread(store, await file.read(2000001))
    return await db.get(
        "update users set photo=:s where id=:id returning photo",
        s="/api/v1" + path,
        **user,
    )
