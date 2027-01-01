//! Experimental deterministic lexical diagnostics. No I/O, model or state.
use std::collections::HashSet;
pub const MAX_TEXT_BYTES: usize = 1_048_576;
pub const MAX_PREVIOUS: usize = 3;
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MetricError {
    TextTooLarge,
    TooManyPrevious,
}
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct QualityMetrics {
    pub echo: f64,
    pub overlap: f64,
}
fn bounded(input: &str) -> Result<(), MetricError> {
    if input.len() > MAX_TEXT_BYTES {
        return Err(MetricError::TextTooLarge);
    }
    Ok(())
}

// Python 3.12 str.isspace() recognizes these C0 separators in addition to
// the Unicode White_Space property. Explicit table also fixes semantics
// independently of Rust's Unicode version.
fn py_space(c: char) -> bool {
    matches!(c, '\u{0009}'..='\u{000d}' | '\u{001c}'..='\u{0020}' |
        '\u{0085}' | '\u{00a0}' | '\u{1680}' | '\u{2000}'..='\u{200a}' |
        '\u{2028}' | '\u{2029}' | '\u{202f}' | '\u{205f}' | '\u{3000}')
}

const QUERY_PUNCT: &str = "，。！？、；：,.!?;:";
const BIGRAM_PUNCT: &str = "，。！？、；：,.!?;:\"'()（）";
// Source _STOP in quality.py contains words and characters; only single-codepoint
// entries can match the existing per-character iteration. Preserve exact case.
const STOP_CHARS: &str = "的了吗呢吧啊呀是在有和就都也还这那我你他她它们个一不要会能把被让给对与及或但且而ai";

fn round4(x: f64) -> f64 {
    // Decimal formatting of the actual binary float, including ties to even,
    // matches CPython round(x, 4) for these nonnegative bounded finite ratios.
    format!("{x:.4}").parse().expect("finite ratio")
}

fn echo_prepared(query: &str, lower_reply: &str) -> f64 {
    let seen: HashSet<char> = lower_reply.chars().collect();
    let mut n: usize = 0;
    let mut hits: usize = 0;
    for c in query.chars() {
        if !QUERY_PUNCT.contains(c) && !STOP_CHARS.contains(c) && !py_space(c) {
            n += 1;
            if seen.contains(&c) { hits += 1; }
        }
    }
    if n == 0 { 1.0 } else { round4(hits as f64 / n as f64) }
}

fn bigrams(text: &str) -> HashSet<(char, char)> {
    let mut last = None;
    let mut pairs = HashSet::new();
    for c in text.chars().filter(|&c| !py_space(c) && !BIGRAM_PUNCT.contains(c)) {
        if let Some(prev) = last { pairs.insert((prev, c)); }
        last = Some(c);
    }
    pairs
}
fn overlap(reply: &str, previous: &[&str]) -> f64 {
    let current = bigrams(reply);
    if current.is_empty() { return 0.0; }
    let mut hits = 0;
    for prior in previous {
        let old = bigrams(prior);
        hits = hits.max(current.intersection(&old).count());
    }
    round4(hits as f64 / current.len() as f64)
}

/// Schema v1: query, exact host-lowered reply, original reply, at most 3 newest
/// previous replies. Host lower() is retained to preserve Python Unicode
/// contextual/language-table semantics. Previous order does not affect max.
pub fn evaluate(query: &str, lower_reply: &str, reply: &str, previous: &[&str])
    -> Result<QualityMetrics, MetricError>
{
    bounded(query)?;
    bounded(lower_reply)?;
    bounded(reply)?;
    if previous.len() > MAX_PREVIOUS { return Err(MetricError::TooManyPrevious); }
    for p in previous { bounded(p)?; }
    Ok(QualityMetrics { echo: echo_prepared(query, lower_reply), overlap: overlap(reply, previous) })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn empty_and_punctuation() {
        assert_eq!(evaluate("我， 也？", "x", "。", &["。"]).unwrap(),
            QualityMetrics {echo: 1.0, overlap: 0.0});
    }
    #[test]
    fn distinct_bigrams_and_last_three() {
        assert_eq!(evaluate("密码", "密码", "你好你好！", &["你好", "好你", "我们"]).unwrap(),
            QualityMetrics {echo: 1.0, overlap: 0.5});
    }
    #[test]
    fn whitespace_python_controls() {
        assert_eq!(evaluate("甲\u{001c}乙", "甲", "甲\u{001e}乙", &["甲乙"]).unwrap(),
            QualityMetrics {echo: 0.5, overlap: 1.0});
    }
    #[test]
    fn utf8_scalar_not_bytes() {
        assert_eq!(evaluate("😀𠀀", "😀", "😀𠀀", &["😀𠀀"]).unwrap(),
            QualityMetrics {echo: 0.5, overlap: 1.0});
    }
    #[test]
    fn exact_case() {
        assert_eq!(evaluate("A你", "a", "a", &[]).unwrap().echo, 0.0);
    }
    #[test]
    fn bounds() {
        let large = "a".repeat(MAX_TEXT_BYTES + 1);
        assert_eq!(evaluate(&large, "", "", &[]), Err(MetricError::TextTooLarge));
        assert_eq!(evaluate("", "", "", &["","","",""]), Err(MetricError::TooManyPrevious));
    }
}
