//! Reproductor de audio nativo (Windows `winmm.dll` sin crates externos) +
//! sintetizador PCM WAV 16-bit 44.1 kHz para generar SFX iniciales jugables.

use std::fs;
use std::path::{Path, PathBuf};

#[cfg(windows)]
mod winmm {
    pub const SND_ASYNC: u32 = 0x0001;
    pub const SND_NODEFAULT: u32 = 0x0002;
    pub const SND_FILENAME: u32 = 0x0002_0000;

    #[link(name = "winmm")]
    extern "system" {
        pub fn PlaySoundW(psz_sound: *const u16, hmod: usize, fdw_sound: u32) -> i32;
        pub fn mciSendStringW(
            lpsz_command: *const u16,
            lpsz_return_string: *mut u16,
            cch_return: u32,
            hwnd_callback: usize,
        ) -> u32;
    }

    pub fn to_wide(s: &str) -> Vec<u16> {
        s.encode_utf16().chain(std::iter::once(0)).collect()
    }

    pub fn mci(cmd: &str) {
        let w = to_wide(cmd);
        unsafe {
            mciSendStringW(w.as_ptr(), std::ptr::null_mut(), 0, 0);
        }
    }
}

pub struct AudioEngine {
    pub master_volume: f32,
    pub currently_playing: Option<String>,
    bgm_open: bool,
}

impl Default for AudioEngine {
    fn default() -> Self {
        Self {
            master_volume: 0.8,
            currently_playing: None,
            bgm_open: false,
        }
    }
}

impl AudioEngine {
    pub fn set_master_volume(&mut self, v: f32) {
        self.master_volume = v.clamp(0.0, 1.0);
        #[cfg(windows)]
        if self.bgm_open {
            let vol = (self.master_volume * 1000.0).round() as u32;
            winmm::mci(&format!("setaudio arco_bgm volume to {vol}"));
        }
    }

    pub fn play_sfx_file(&mut self, path: &Path) {
        if self.master_volume <= 0.005 || !path.is_file() {
            return;
        }
        let ext = path
            .extension()
            .and_then(|s| s.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        self.currently_playing = path
            .file_name()
            .and_then(|s| s.to_str())
            .map(|s| s.to_string());
        #[cfg(windows)]
        {
            if ext == "wav" {
                let w = winmm::to_wide(&path.to_string_lossy());
                unsafe {
                    winmm::PlaySoundW(
                        w.as_ptr(),
                        0,
                        winmm::SND_FILENAME | winmm::SND_ASYNC | winmm::SND_NODEFAULT,
                    );
                }
            } else {
                let p = path.to_string_lossy().replace('"', "");
                winmm::mci("close arco_sfx");
                winmm::mci(&format!("open \"{p}\" alias arco_sfx"));
                let vol = (self.master_volume * 1000.0).round() as u32;
                winmm::mci(&format!("setaudio arco_sfx volume to {vol}"));
                winmm::mci("play arco_sfx from 0");
            }
        }
        #[cfg(not(windows))]
        let _ = ext;
    }

    pub fn play_bgm(&mut self, path: &Path, volume: f32, looping: bool) {
        if !path.is_file() {
            return;
        }
        self.stop_bgm();
        self.currently_playing = path
            .file_name()
            .and_then(|s| s.to_str())
            .map(|s| s.to_string());
        #[cfg(windows)]
        {
            let p = path.to_string_lossy().replace('"', "");
            winmm::mci(&format!("open \"{p}\" alias arco_bgm"));
            let vol = (volume.clamp(0.0, 1.0) * self.master_volume * 1000.0).round() as u32;
            winmm::mci(&format!("setaudio arco_bgm volume to {vol}"));
            if looping {
                winmm::mci("play arco_bgm repeat");
            } else {
                winmm::mci("play arco_bgm from 0");
            }
        }
        #[cfg(not(windows))]
        let _ = (volume, looping);
        self.bgm_open = true;
    }

    pub fn stop_bgm(&mut self) {
        #[cfg(windows)]
        if self.bgm_open {
            winmm::mci("stop arco_bgm");
            winmm::mci("close arco_bgm");
        }
        self.bgm_open = false;
    }

    pub fn stop_all(&mut self) {
        #[cfg(windows)]
        unsafe {
            winmm::PlaySoundW(std::ptr::null(), 0, 0);
            winmm::mci("close arco_sfx");
        }
        self.stop_bgm();
        self.currently_playing = None;
    }
}

fn build_wav_pcm16(samples: &[f32], sample_rate: u32) -> Vec<u8> {
    let data_len = (samples.len() * 2) as u32;
    let file_size = 36 + data_len;
    let mut out = Vec::with_capacity((44 + data_len) as usize);
    out.extend_from_slice(b"RIFF");
    out.extend_from_slice(&file_size.to_le_bytes());
    out.extend_from_slice(b"WAVE");
    out.extend_from_slice(b"fmt ");
    out.extend_from_slice(&16u32.to_le_bytes());
    out.extend_from_slice(&1u16.to_le_bytes()); // PCM
    out.extend_from_slice(&1u16.to_le_bytes()); // mono
    out.extend_from_slice(&sample_rate.to_le_bytes());
    out.extend_from_slice(&(sample_rate * 2).to_le_bytes());
    out.extend_from_slice(&2u16.to_le_bytes());
    out.extend_from_slice(&16u16.to_le_bytes());
    out.extend_from_slice(b"data");
    out.extend_from_slice(&data_len.to_le_bytes());
    for &s in samples {
        let v = (s.clamp(-1.0, 1.0) * 32767.0) as i16;
        out.extend_from_slice(&v.to_le_bytes());
    }
    out
}

pub fn generate_starter_sfx_pack(dir: &Path) -> Result<Vec<PathBuf>, String> {
    fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    let sr = 44_100u32;
    let tau = std::f32::consts::TAU;
    let mut created = Vec::new();

    // moneda.wav (arpegio brillante corto)
    let coin_n = (sr as f32 * 0.24) as usize;
    let coin: Vec<f32> = (0..coin_n)
        .map(|i| {
            let t = i as f32 / sr as f32;
            let freq = if t < 0.08 { 987.77 } else { 1318.5 };
            let env = (1.0 - t / 0.24).powf(1.8);
            (t * freq * tau).sin() * env * 0.55
        })
        .collect();
    let p_coin = dir.join("moneda.wav");
    fs::write(&p_coin, build_wav_pcm16(&coin, sr)).map_err(|e| e.to_string())?;
    created.push(p_coin);

    // salto.wav (barrido ascendente)
    let jump_n = (sr as f32 * 0.18) as usize;
    let mut phase = 0.0_f32;
    let jump: Vec<f32> = (0..jump_n)
        .map(|i| {
            let t = i as f32 / sr as f32;
            let u = t / 0.18;
            let freq = 190.0 + u * 440.0;
            phase += freq * tau / sr as f32;
            let env = (1.0 - u).powf(1.4);
            phase.sin() * env * 0.45
        })
        .collect();
    let p_jump = dir.join("salto.wav");
    fs::write(&p_jump, build_wav_pcm16(&jump, sr)).map_err(|e| e.to_string())?;
    created.push(p_jump);

    // meta.wav (fanfarria triunfal)
    let goal_n = (sr as f32 * 0.72) as usize;
    let notes = [523.25_f32, 659.25, 783.99, 1046.5];
    let goal: Vec<f32> = (0..goal_n)
        .map(|i| {
            let t = i as f32 / sr as f32;
            let idx = ((t / 0.16) as usize).min(notes.len() - 1);
            let local_t = t - idx as f32 * 0.16;
            let env = if idx == notes.len() - 1 {
                (1.0 - local_t / 0.28).clamp(0.0, 1.0)
            } else {
                0.95
            };
            let s = (t * notes[idx] * tau).sin() * 0.6 + (t * notes[idx] * 2.0 * tau).sin() * 0.2;
            s * env * 0.45
        })
        .collect();
    let p_goal = dir.join("meta.wav");
    fs::write(&p_goal, build_wav_pcm16(&goal, sr)).map_err(|e| e.to_string())?;
    created.push(p_goal);

    // impulso.wav (whoosh elástico)
    let boost_n = (sr as f32 * 0.28) as usize;
    let mut bp = 0.0_f32;
    let boost: Vec<f32> = (0..boost_n)
        .map(|i| {
            let t = i as f32 / sr as f32;
            let u = t / 0.28;
            bp += (140.0 + u * 620.0) * tau / sr as f32;
            bp.sin() * (1.0 - u) * 0.5
        })
        .collect();
    let p_boost = dir.join("impulso.wav");
    fs::write(&p_boost, build_wav_pcm16(&boost, sr)).map_err(|e| e.to_string())?;
    created.push(p_boost);

    // ambiente.wav (acorde suave en pad de 1.5s)
    let amb_n = (sr as f32 * 1.5) as usize;
    let amb: Vec<f32> = (0..amb_n)
        .map(|i| {
            let t = i as f32 / sr as f32;
            let lfo = 0.75 + 0.25 * (t * tau / 1.5).sin();
            let s = (t * 220.0 * tau).sin() * 0.4
                + (t * 277.18 * tau).sin() * 0.25
                + (t * 329.63 * tau).sin() * 0.25;
            s * lfo * 0.22
        })
        .collect();
    let p_amb = dir.join("ambiente.wav");
    fs::write(&p_amb, build_wav_pcm16(&amb, sr)).map_err(|e| e.to_string())?;
    created.push(p_amb);

    Ok(created)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, SystemTime, UNIX_EPOCH};

    #[test]
    fn starter_sfx_pack_produces_valid_wav_headers() {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or(Duration::from_secs(1))
            .as_nanos();
        let dir = std::env::temp_dir().join(format!("arco_sfx_{nanos}"));
        let files = generate_starter_sfx_pack(&dir).expect("gen sfx");
        assert_eq!(files.len(), 5);
        for f in &files {
            let b = fs::read(f).expect("read wav");
            assert!(b.len() > 44);
            assert_eq!(&b[0..4], b"RIFF");
            assert_eq!(&b[8..12], b"WAVE");
            assert_eq!(&b[12..16], b"fmt ");
        }
        let _ = fs::remove_dir_all(&dir);
    }
}
