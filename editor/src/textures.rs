//! Carga de texturas PBR e imágenes HDRI (`.png`, `.bmp`, `.tga`, `.ppm`, `.hdr`, `.jpg`),
//! redimensionado bilineal y generador de texturas iniciales PBR + cielo HDRI.

use std::fs::{self, File};
use std::io::{BufWriter, Cursor};
use std::path::{Path, PathBuf};

#[derive(Clone, Debug)]
pub struct DecodedImage {
    pub width: u32,
    pub height: u32,
    pub rgba: Vec<u8>,
}

impl DecodedImage {
    #[allow(dead_code)]
    pub fn solid(width: u32, height: u32, color: [u8; 4]) -> Self {
        let count = (width as usize) * (height as usize);
        let mut rgba = Vec::with_capacity(count * 4);
        for _ in 0..count {
            rgba.extend_from_slice(&color);
        }
        Self { width, height, rgba }
    }
}

pub fn load_png_bytes(bytes: &[u8]) -> Result<DecodedImage, String> {
    let mut decoder = png::Decoder::new(Cursor::new(bytes));
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let mut reader = decoder.read_info().map_err(|e| format!("PNG inválido: {e}"))?;
    let mut buf = vec![0; reader.output_buffer_size().unwrap_or(0)];
    let info = reader
        .next_frame(&mut buf)
        .map_err(|e| format!("error decodificando frame PNG: {e}"))?;
    let data = &buf[..info.buffer_size()];
    let (w, h) = (info.width, info.height);
    let mut rgba = Vec::with_capacity((w as usize) * (h as usize) * 4);
    match info.color_type {
        png::ColorType::Rgba => rgba.extend_from_slice(data),
        png::ColorType::Rgb => {
            for px in data.chunks_exact(3) {
                rgba.extend_from_slice(&[px[0], px[1], px[2], 255]);
            }
        }
        png::ColorType::GrayscaleAlpha => {
            for px in data.chunks_exact(2) {
                rgba.extend_from_slice(&[px[0], px[0], px[0], px[1]]);
            }
        }
        png::ColorType::Grayscale => {
            for &g in data {
                rgba.extend_from_slice(&[g, g, g, 255]);
            }
        }
        _ => return Err("tipo de color PNG no soportado".into()),
    }
    Ok(DecodedImage { width: w, height: h, rgba })
}

pub fn save_png_rgba(path: &Path, img: &DecodedImage) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let file = File::create(path).map_err(|e| e.to_string())?;
    let mut encoder = png::Encoder::new(BufWriter::new(file), img.width, img.height);
    encoder.set_color(png::ColorType::Rgba);
    encoder.set_depth(png::BitDepth::Eight);
    let mut writer = encoder.write_header().map_err(|e| e.to_string())?;
    writer
        .write_image_data(&img.rgba)
        .map_err(|e| e.to_string())
}

fn load_bmp_bytes(bytes: &[u8]) -> Result<DecodedImage, String> {
    if bytes.len() < 54 || &bytes[0..2] != b"BM" {
        return Err("cabecera BMP inválida".into());
    }
    let off = u32::from_le_bytes([bytes[10], bytes[11], bytes[12], bytes[13]]) as usize;
    let w = i32::from_le_bytes([bytes[18], bytes[19], bytes[20], bytes[21]]);
    let h_signed = i32::from_le_bytes([bytes[22], bytes[23], bytes[24], bytes[25]]);
    let bpp = u16::from_le_bytes([bytes[28], bytes[29]]) as usize;
    if w <= 0 || h_signed == 0 || (bpp != 24 && bpp != 32) {
        return Err("BMP no soportado (requiere 24 o 32 bits)".into());
    }
    let width = w as u32;
    let top_down = h_signed < 0;
    let height = h_signed.unsigned_abs();
    let ch = bpp / 8;
    let row_stride = ((width as usize * ch) + 3) & !3;
    let mut rgba = vec![255u8; (width as usize) * (height as usize) * 4];
    for y in 0..height as usize {
        let src_y = if top_down { y } else { height as usize - 1 - y };
        let src_row = off + src_y * row_stride;
        for x in 0..width as usize {
            let si = src_row + x * ch;
            if si + ch > bytes.len() {
                break;
            }
            let di = (y * width as usize + x) * 4;
            rgba[di] = bytes[si + 2];
            rgba[di + 1] = bytes[si + 1];
            rgba[di + 2] = bytes[si];
            rgba[di + 3] = if ch == 4 { bytes[si + 3] } else { 255 };
        }
    }
    Ok(DecodedImage { width, height, rgba })
}

fn load_tga_bytes(bytes: &[u8]) -> Result<DecodedImage, String> {
    if bytes.len() < 18 {
        return Err("cabecera TGA inválida".into());
    }
    let id_len = bytes[0] as usize;
    let img_type = bytes[2];
    let width = u16::from_le_bytes([bytes[12], bytes[13]]) as u32;
    let height = u16::from_le_bytes([bytes[14], bytes[15]]) as u32;
    let bpp = bytes[16] as usize;
    let desc = bytes[17];
    if width == 0 || height == 0 || (bpp != 24 && bpp != 32) {
        return Err("TGA no soportado (requiere 24 o 32 bits)".into());
    }
    let ch = bpp / 8;
    let top_origin = (desc & 0x20) != 0;
    let total = (width as usize) * (height as usize);
    let mut pixels = vec![255u8; total * 4];
    let mut si = 18 + id_len;
    let mut pi = 0usize;
    if img_type == 2 {
        while pi < total && si + ch <= bytes.len() {
            let di = pi * 4;
            pixels[di] = bytes[si + 2];
            pixels[di + 1] = bytes[si + 1];
            pixels[di + 2] = bytes[si];
            pixels[di + 3] = if ch == 4 { bytes[si + 3] } else { 255 };
            si += ch;
            pi += 1;
        }
    } else if img_type == 10 {
        while pi < total && si < bytes.len() {
            let hdr = bytes[si];
            si += 1;
            let count = (hdr & 0x7F) as usize + 1;
            if (hdr & 0x80) != 0 {
                if si + ch > bytes.len() {
                    break;
                }
                let px = [bytes[si + 2], bytes[si + 1], bytes[si], if ch == 4 { bytes[si + 3] } else { 255 }];
                si += ch;
                for _ in 0..count {
                    if pi >= total { break; }
                    pixels[pi * 4..pi * 4 + 4].copy_from_slice(&px);
                    pi += 1;
                }
            } else {
                for _ in 0..count {
                    if pi >= total || si + ch > bytes.len() { break; }
                    let di = pi * 4;
                    pixels[di] = bytes[si + 2];
                    pixels[di + 1] = bytes[si + 1];
                    pixels[di + 2] = bytes[si];
                    pixels[di + 3] = if ch == 4 { bytes[si + 3] } else { 255 };
                    si += ch;
                    pi += 1;
                }
            }
        }
    } else {
        return Err("tipo TGA no soportado (usa tipo 2 o 10 RLE)".into());
    }
    if !top_origin {
        let mut flipped = vec![255u8; total * 4];
        let row_b = width as usize * 4;
        for y in 0..height as usize {
            let sy = height as usize - 1 - y;
            flipped[y * row_b..(y + 1) * row_b]
                .copy_from_slice(&pixels[sy * row_b..(sy + 1) * row_b]);
        }
        pixels = flipped;
    }
    Ok(DecodedImage { width, height, rgba: pixels })
}

fn load_ppm_bytes(bytes: &[u8]) -> Result<DecodedImage, String> {
    let mut pos = 0usize;
    let mut tokens = Vec::new();
    while tokens.len() < 4 && pos < bytes.len() {
        while pos < bytes.len() && bytes[pos].is_ascii_whitespace() {
            pos += 1;
        }
        if pos < bytes.len() && bytes[pos] == b'#' {
            while pos < bytes.len() && bytes[pos] != b'\n' {
                pos += 1;
            }
            continue;
        }
        let start = pos;
        while pos < bytes.len() && !bytes[pos].is_ascii_whitespace() {
            pos += 1;
        }
        if start < pos {
            tokens.push(std::str::from_utf8(&bytes[start..pos]).map_err(|_| "PPM inválido")?);
        }
    }
    if tokens.len() < 4 || tokens[0] != "P6" {
        return Err("solo se soporta PPM binario P6".into());
    }
    let width: u32 = tokens[1].parse().map_err(|_| "ancho PPM inválido")?;
    let height: u32 = tokens[2].parse().map_err(|_| "alto PPM inválido")?;
    if pos < bytes.len() && bytes[pos].is_ascii_whitespace() {
        pos += 1;
    }
    let count = (width as usize) * (height as usize);
    let mut rgba = vec![255u8; count * 4];
    for i in 0..count {
        let si = pos + i * 3;
        if si + 3 > bytes.len() {
            break;
        }
        rgba[i * 4] = bytes[si];
        rgba[i * 4 + 1] = bytes[si + 1];
        rgba[i * 4 + 2] = bytes[si + 2];
    }
    Ok(DecodedImage { width, height, rgba })
}

fn rgbe_to_u8_rgb(r: u8, g: u8, b: u8, e: u8) -> [u8; 3] {
    if e == 0 {
        return [0, 0, 0];
    }
    let f = (2.0_f32).powi(e as i32 - 128 - 8);
    let tonemap = |v: f32| -> u8 {
        let m = v / (1.0 + v);
        (m.powf(1.0 / 2.2).clamp(0.0, 1.0) * 255.0) as u8
    };
    [
        tonemap(r as f32 * f),
        tonemap(g as f32 * f),
        tonemap(b as f32 * f),
    ]
}

fn load_hdr_bytes(bytes: &[u8]) -> Result<DecodedImage, String> {
    let mut pos = 0usize;
    let mut header_end = false;
    while pos < bytes.len() {
        let line_end = bytes[pos..].iter().position(|&b| b == b'\n').unwrap_or(bytes.len() - pos);
        let line = std::str::from_utf8(&bytes[pos..pos + line_end]).unwrap_or("").trim();
        pos += line_end + 1;
        if line.is_empty() {
            header_end = true;
            break;
        }
    }
    if !header_end {
        return Err("cabecera HDR incompleta".into());
    }
    let res_end = bytes[pos..].iter().position(|&b| b == b'\n').unwrap_or(bytes.len() - pos);
    let res_line = std::str::from_utf8(&bytes[pos..pos + res_end]).unwrap_or("").trim();
    pos += res_end + 1;
    let toks: Vec<&str> = res_line.split_whitespace().collect();
    if toks.len() != 4 {
        return Err("resolución HDR inválida".into());
    }
    let height: u32 = toks[1].parse().map_err(|_| "alto HDR inválido")?;
    let width: u32 = toks[3].parse().map_err(|_| "ancho HDR inválido")?;
    let w = width as usize;
    let h = height as usize;
    let mut rgba = vec![255u8; w * h * 4];
    let mut scan = vec![0u8; w * 4];

    for y in 0..h {
        let is_rle = pos + 4 <= bytes.len()
            && bytes[pos] == 2
            && bytes[pos + 1] == 2
            && (((bytes[pos + 2] as usize) << 8) | bytes[pos + 3] as usize) == w;
        if is_rle {
            pos += 4;
            for ch in 0..4 {
                let mut x = 0usize;
                while x < w && pos < bytes.len() {
                    let count = bytes[pos] as usize;
                    pos += 1;
                    if count > 128 {
                        let run = count - 128;
                        let val = bytes.get(pos).copied().unwrap_or(0);
                        pos += 1;
                        for _ in 0..run {
                            if x < w {
                                scan[x * 4 + ch] = val;
                                x += 1;
                            }
                        }
                    } else {
                        for _ in 0..count {
                            if x < w && pos < bytes.len() {
                                scan[x * 4 + ch] = bytes[pos];
                                pos += 1;
                                x += 1;
                            }
                        }
                    }
                }
            }
        } else {
            let need = w * 4;
            let avail = need.min(bytes.len().saturating_sub(pos));
            scan[..avail].copy_from_slice(&bytes[pos..pos + avail]);
            pos += avail;
        }
        for x in 0..w {
            let rgb = rgbe_to_u8_rgb(scan[x * 4], scan[x * 4 + 1], scan[x * 4 + 2], scan[x * 4 + 3]);
            let di = (y * w + x) * 4;
            rgba[di] = rgb[0];
            rgba[di + 1] = rgb[1];
            rgba[di + 2] = rgb[2];
        }
    }
    Ok(DecodedImage { width, height, rgba })
}

#[cfg(windows)]
fn convert_jpg_via_powershell(src: &Path, dst_png: &Path) -> Result<(), String> {
    if let Some(parent) = dst_png.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let s = src.to_string_lossy().replace('\'', "''");
    let d = dst_png.to_string_lossy().replace('\'', "''");
    let cmd = format!(
        "Add-Type -AssemblyName System.Drawing; $img = [System.Drawing.Image]::FromFile('{s}'); $img.Save('{d}', [System.Drawing.Imaging.ImageFormat]::Png); $img.Dispose()"
    );
    let status = std::process::Command::new("powershell")
        .args(["-NoProfile", "-Command", &cmd])
        .status()
        .map_err(|e| format!("no se pudo convertir JPG: {e}"))?;
    if !status.success() {
        return Err("conversión JPG -> PNG falló en System.Drawing".into());
    }
    Ok(())
}

pub fn load_image(path: &Path) -> Result<DecodedImage, String> {
    let ext = path
        .extension()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    match ext.as_str() {
        "png" => {
            let b = fs::read(path).map_err(|e| e.to_string())?;
            load_png_bytes(&b)
        }
        "bmp" => {
            let b = fs::read(path).map_err(|e| e.to_string())?;
            load_bmp_bytes(&b)
        }
        "tga" => {
            let b = fs::read(path).map_err(|e| e.to_string())?;
            load_tga_bytes(&b)
        }
        "ppm" => {
            let b = fs::read(path).map_err(|e| e.to_string())?;
            load_ppm_bytes(&b)
        }
        "hdr" => {
            let b = fs::read(path).map_err(|e| e.to_string())?;
            load_hdr_bytes(&b)
        }
        "jpg" | "jpeg" => {
            #[cfg(windows)]
            {
                let stem = path
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("tex");
                let cached = std::env::temp_dir()
                    .join("arco_tex_cache")
                    .join(format!("{stem}.png"));
                if !cached.is_file() {
                    convert_jpg_via_powershell(path, &cached)?;
                }
                let b = fs::read(&cached).map_err(|e| e.to_string())?;
                load_png_bytes(&b)
            }
            #[cfg(not(windows))]
            {
                Err("JPG requiere PNG/BMP/TGA/HDR en esta plataforma".into())
            }
        }
        _ => Err(format!("formato de imagen no soportado: .{ext}")),
    }
}

pub fn resize_rgba(img: &DecodedImage, new_w: u32, new_h: u32) -> DecodedImage {
    if img.width == new_w && img.height == new_h {
        return img.clone();
    }
    let nw = new_w.max(1);
    let nh = new_h.max(1);
    let mut out = vec![0u8; (nw as usize) * (nh as usize) * 4];
    let sw = img.width.max(1) as f32;
    let sh = img.height.max(1) as f32;
    for y in 0..nh {
        let fy = (y as f32 + 0.5) * sh / nh as f32 - 0.5;
        let y0 = fy.floor().clamp(0.0, sh - 1.0) as u32;
        let y1 = (y0 + 1).min(img.height.saturating_sub(1));
        let wy = (fy - y0 as f32).clamp(0.0, 1.0);
        for x in 0..nw {
            let fx = (x as f32 + 0.5) * sw / nw as f32 - 0.5;
            let x0 = fx.floor().clamp(0.0, sw - 1.0) as u32;
            let x1 = (x0 + 1).min(img.width.saturating_sub(1));
            let wx = (fx - x0 as f32).clamp(0.0, 1.0);
            let i00 = ((y0 * img.width + x0) * 4) as usize;
            let i10 = ((y0 * img.width + x1) * 4) as usize;
            let i01 = ((y1 * img.width + x0) * 4) as usize;
            let i11 = ((y1 * img.width + x1) * 4) as usize;
            let di = ((y * nw + x) * 4) as usize;
            for c in 0..4 {
                let top = img.rgba[i00 + c] as f32 * (1.0 - wx) + img.rgba[i10 + c] as f32 * wx;
                let bot = img.rgba[i01 + c] as f32 * (1.0 - wx) + img.rgba[i11 + c] as f32 * wx;
                out[di + c] = (top * (1.0 - wy) + bot * wy).clamp(0.0, 255.0) as u8;
            }
        }
    }
    DecodedImage { width: nw, height: nh, rgba: out }
}

/// Genera un paquete inicial de texturas PBR `.png` (albedo + normal maps) y un cielo `.hdr`.
pub fn generate_starter_textures(dir: &Path) -> Result<Vec<PathBuf>, String> {
    fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    let mut created = Vec::new();
    let sz = 256u32;

    // 1. Ladrillo albedo + normal map
    let mut brick_a = vec![0u8; (sz * sz * 4) as usize];
    let mut brick_n = vec![0u8; (sz * sz * 4) as usize];
    let mut height = vec![0.0_f32; (sz * sz) as usize];
    for y in 0..sz {
        for x in 0..sz {
            let row = y / 32;
            let bx = (x + (row % 2) * 32) % 64;
            let by = y % 32;
            let mortar = bx < 4 || by < 4;
            let h = (((x.wrapping_mul(37) ^ y.wrapping_mul(91)) & 31) as f32) / 31.0;
            let di = ((y * sz + x) * 4) as usize;
            if mortar {
                brick_a[di..di + 4].copy_from_slice(&[138, 132, 122, 255]);
                height[(y * sz + x) as usize] = 0.25;
            } else {
                let tint = ((row.wrapping_mul(13) + (x + (row % 2) * 32) / 64 * 7) % 3) as f32 * 10.0;
                brick_a[di] = (158.0 + tint + h * 18.0).min(255.0) as u8;
                brick_a[di + 1] = (72.0 + tint * 0.5 + h * 12.0).min(255.0) as u8;
                brick_a[di + 2] = (54.0 + h * 10.0).min(255.0) as u8;
                brick_a[di + 3] = 255;
                height[(y * sz + x) as usize] = 0.85 + h * 0.12;
            }
        }
    }
    for y in 0..sz {
        for x in 0..sz {
            let hx = height[(y * sz + (x + 1) % sz) as usize]
                - height[(y * sz + (x + sz - 1) % sz) as usize];
            let hy = height[(((y + 1) % sz) * sz + x) as usize]
                - height[(((y + sz - 1) % sz) * sz + x) as usize];
            let nx = -hx * 3.2;
            let ny = -hy * 3.2;
            let nz = 1.0_f32;
            let len = (nx * nx + ny * ny + nz * nz).sqrt().max(1e-5);
            let di = ((y * sz + x) * 4) as usize;
            brick_n[di] = (((nx / len) * 0.5 + 0.5) * 255.0) as u8;
            brick_n[di + 1] = (((ny / len) * 0.5 + 0.5) * 255.0) as u8;
            brick_n[di + 2] = (((nz / len) * 0.5 + 0.5) * 255.0) as u8;
            brick_n[di + 3] = 255;
        }
    }
    let p1 = dir.join("ladrillo_albedo.png");
    save_png_rgba(&p1, &DecodedImage { width: sz, height: sz, rgba: brick_a })?;
    created.push(p1);
    let p2 = dir.join("ladrillo_normal.png");
    save_png_rgba(&p2, &DecodedImage { width: sz, height: sz, rgba: brick_n })?;
    created.push(p2);

    // 2. Madera albedo
    let mut wood = vec![0u8; (sz * sz * 4) as usize];
    for y in 0..sz {
        for x in 0..sz {
            let plank = (y / 42) as f32;
            let seam = y % 42 < 2;
            let grain = ((x as f32 * 0.08 + plank * 3.1).sin() * 0.5 + 0.5)
                * ((y as f32 * 0.45 + (x as f32 * 0.04).sin() * 4.0).sin() * 0.5 + 0.5);
            let di = ((y * sz + x) * 4) as usize;
            if seam {
                wood[di..di + 4].copy_from_slice(&[64, 38, 22, 255]);
            } else {
                wood[di] = (128.0 + grain * 48.0).min(255.0) as u8;
                wood[di + 1] = (78.0 + grain * 30.0).min(255.0) as u8;
                wood[di + 2] = (44.0 + grain * 18.0).min(255.0) as u8;
                wood[di + 3] = 255;
            }
        }
    }
    let p3 = dir.join("madera_albedo.png");
    save_png_rgba(&p3, &DecodedImage { width: sz, height: sz, rgba: wood })?;
    created.push(p3);

    // 3. Metal industrial
    let mut metal = vec![0u8; (sz * sz * 4) as usize];
    for y in 0..sz {
        for x in 0..sz {
            let seam = x % 64 < 3 || y % 64 < 3;
            let rivet = ((x % 64 == 8 || x % 64 == 56) && (y % 64 == 8 || y % 64 == 56))
                || ((x % 64 == 9 || x % 64 == 55) && (y % 64 == 8 || y % 64 == 56));
            let brush = (((x.wrapping_mul(17) + y.wrapping_mul(3)) & 15) as f32) / 15.0;
            let v = if seam { 72.0 } else if rivet { 205.0 } else { 142.0 + brush * 18.0 };
            let di = ((y * sz + x) * 4) as usize;
            metal[di] = (v * 0.94) as u8;
            metal[di + 1] = (v * 0.98) as u8;
            metal[di + 2] = v.min(255.0) as u8;
            metal[di + 3] = 255;
        }
    }
    let p4 = dir.join("metal_albedo.png");
    save_png_rgba(&p4, &DecodedImage { width: sz, height: sz, rgba: metal })?;
    created.push(p4);

    // 4. Damero UV de calibración
    let mut checker = vec![0u8; (sz * sz * 4) as usize];
    for y in 0..sz {
        for x in 0..sz {
            let light = ((x / 32) + (y / 32)) % 2 == 0;
            let di = ((y * sz + x) * 4) as usize;
            if light {
                checker[di..di + 4].copy_from_slice(&[226, 232, 240, 255]);
            } else {
                checker[di..di + 4].copy_from_slice(&[58, 72, 96, 255]);
            }
        }
    }
    let p5 = dir.join("damero_uv.png");
    save_png_rgba(&p5, &DecodedImage { width: sz, height: sz, rgba: checker })?;
    created.push(p5);

    // 5. Cielo equirectangular HDR (Radiance sin RLE)
    let hw = 128u32;
    let hh = 64u32;
    let mut hdr = format!("#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y {hh} +X {hw}\n").into_bytes();
    for y in 0..hh {
        let v = y as f32 / (hh - 1) as f32;
        for x in 0..hw {
            let u = x as f32 / (hw - 1) as f32;
            let t = (1.0 - v).clamp(0.0, 1.0);
            let sun_dx = (u - 0.62).abs();
            let sun_dy = (v - 0.38).abs();
            let sun = (-((sun_dx * sun_dx + sun_dy * sun_dy) * 160.0)).exp() * 4.0;
            let r = (0.18 + 0.95 * (1.0 - t).powf(2.4) + sun).clamp(0.0, 8.0);
            let g = (0.28 + 0.42 * (1.0 - t).powf(1.8) + sun * 0.72).clamp(0.0, 8.0);
            let b = (0.65 * t + 0.25 * (1.0 - t) + sun * 0.38).clamp(0.0, 8.0);
            let max_c = r.max(g).max(b);
            if max_c < 1e-6 {
                hdr.extend_from_slice(&[0, 0, 0, 0]);
            } else {
                let exp = max_c.log2().floor() + 1.0;
                let scale = (2.0_f32).powf(8.0 - exp);
                hdr.push((r * scale).clamp(0.0, 255.0) as u8);
                hdr.push((g * scale).clamp(0.0, 255.0) as u8);
                hdr.push((b * scale).clamp(0.0, 255.0) as u8);
                hdr.push((exp + 128.0).clamp(0.0, 255.0) as u8);
            }
        }
    }
    let p6 = dir.join("cielo_atardecer.hdr");
    fs::write(&p6, hdr).map_err(|e| e.to_string())?;
    created.push(p6);

    Ok(created)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, SystemTime, UNIX_EPOCH};

    fn tmp(tag: &str) -> PathBuf {
        let n = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or(Duration::from_secs(1))
            .as_nanos();
        std::env::temp_dir().join(format!("arco_tex_{tag}_{n}"))
    }

    #[test]
    fn png_roundtrip_and_resize() {
        let d = tmp("png");
        let img = DecodedImage::solid(8, 8, [200, 100, 50, 255]);
        let p = d.join("test.png");
        save_png_rgba(&p, &img).expect("save png");
        let loaded = load_image(&p).expect("load png");
        assert_eq!(loaded.width, 8);
        assert_eq!(&loaded.rgba[0..4], &[200, 100, 50, 255]);
        let big = resize_rgba(&loaded, 32, 16);
        assert_eq!(big.width, 32);
        assert_eq!(big.height, 16);
        assert_eq!(big.rgba.len(), 32 * 16 * 4);
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn starter_textures_generate_and_decode_hdr() {
        let d = tmp("starter");
        let files = generate_starter_textures(&d).expect("starter pack");
        assert!(files.len() >= 6);
        let hdr = load_image(&d.join("cielo_atardecer.hdr")).expect("load hdr");
        assert_eq!(hdr.width, 128);
        assert_eq!(hdr.height, 64);
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn bmp_24bit_decodes() {
        let mut b = vec![0u8; 54 + 8];
        b[0..2].copy_from_slice(b"BM");
        b[10..14].copy_from_slice(&54u32.to_le_bytes());
        b[14..18].copy_from_slice(&40u32.to_le_bytes());
        b[18..22].copy_from_slice(&2i32.to_le_bytes());
        b[22..26].copy_from_slice(&1i32.to_le_bytes());
        b[26..28].copy_from_slice(&1u16.to_le_bytes());
        b[28..30].copy_from_slice(&24u16.to_le_bytes());
        // Pixel BGR (azul=10, verde=20, rojo=240)
        b[54..57].copy_from_slice(&[10, 20, 240]);
        let img = load_bmp_bytes(&b).expect("bmp");
        assert_eq!(&img.rgba[0..4], &[240, 20, 10, 255]);
    }

    #[test]
    fn tga_24bit_decodes() {
        let mut t = vec![0u8; 18 + 3];
        t[2] = 2;
        t[12..14].copy_from_slice(&1u16.to_le_bytes());
        t[14..16].copy_from_slice(&1u16.to_le_bytes());
        t[16] = 24;
        t[17] = 0x20;
        t[18..21].copy_from_slice(&[5, 220, 30]);
        let img = load_tga_bytes(&t).expect("tga");
        assert_eq!(&img.rgba[0..4], &[30, 220, 5, 255]);
    }
}
