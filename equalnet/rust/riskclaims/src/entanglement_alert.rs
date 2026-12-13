use serde_json::json;
use sha2::{Digest, Sha256};

#[derive(Debug, PartialEq)]
pub enum InputError {
    BadConfig,
    NonFinite,
    OutOfRange,
    TimeNotIncreasing,
}

#[derive(Clone, Copy, Debug)]
pub struct Config {
    pub baseline_stride_m: f64, // metres per beat, calibrated locally
    pub slack_k: f64,           // dimensionless, 0..1
    pub threshold_h: f64,       // dimensionless, > 0
    pub min_effort_hz: f64,     // below this the animal is treated as resting
    pub max_gap_s: f64,         // statistic resets across longer gaps
}

#[derive(Clone, Copy, Debug)]
pub struct Sample {
    pub t_s: f64,
    pub speed_ms: f64,
    pub effort_hz: f64,
}

#[derive(Debug)]
pub struct Advisory {
    pub t_s: f64,
    pub score: f64,
    pub json: String,
    pub commitment_hex: String,
}

pub struct Detector {
    cfg: Config,
    s: f64,
    last_t: Option<f64>,
}

impl Detector {
    pub fn new(cfg: Config) -> Result<Self, InputError> {
        let ok = [cfg.baseline_stride_m, cfg.slack_k, cfg.threshold_h, cfg.min_effort_hz, cfg.max_gap_s]
            .iter()
            .all(|v| v.is_finite())
            && cfg.baseline_stride_m > 0.0
            && (0.0..1.0).contains(&cfg.slack_k)
            && cfg.threshold_h > 0.0
            && cfg.min_effort_hz >= 0.0
            && cfg.max_gap_s > 0.0;
        if !ok {
            return Err(InputError::BadConfig);
        }
        Ok(Self { cfg, s: 0.0, last_t: None })
    }

    pub fn update(&mut self, x: Sample) -> Result<Option<Advisory>, InputError> {
        if !(x.t_s.is_finite() && x.speed_ms.is_finite() && x.effort_hz.is_finite()) {
            return Err(InputError::NonFinite);
        }
        if !(0.0..=10.0).contains(&x.speed_ms) || !(0.0..=5.0).contains(&x.effort_hz) {
            return Err(InputError::OutOfRange);
        }
        if let Some(prev) = self.last_t {
            if x.t_s <= prev {
                return Err(InputError::TimeNotIncreasing);
            }
            if x.t_s - prev > self.cfg.max_gap_s {
                self.s = 0.0;
            }
        }
        self.last_t = Some(x.t_s);
        if x.effort_hz < self.cfg.min_effort_hz {
            return Ok(None);
        }
        let expected = self.cfg.baseline_stride_m * x.effort_hz;
        let deficit = 1.0 - x.speed_ms / expected;
        self.s = (self.s + deficit - self.cfg.slack_k).max(0.0);
        if self.s <= self.cfg.threshold_h {
            return Ok(None);
        }
        let body = json!({
            "schema": "entanglement-advisory-v1",
            "t_s": x.t_s,
            "score": self.s,
            "class": "possible_drag_anomaly"
        });
        let text = serde_json::to_string(&body).map_err(|_| InputError::NonFinite)?;
        let digest = Sha256::digest(text.as_bytes());
        let adv = Advisory { t_s: x.t_s, score: self.s, json: text, commitment_hex: format!("{:x}", digest) };
        self.s = 0.0;
        Ok(Some(adv))
    }
}
