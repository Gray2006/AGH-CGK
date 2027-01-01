#![forbid(unsafe_code)]
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyList, PyString};
use std::collections::HashSet;

const LIMIT: usize = 4 * 1024 * 1024;
fn punct(c: char) -> bool {
    matches!(
        c,
        '，' | '。' | '！' | '？' | '、' | '；' | '：' | ',' | '.' | '!' | '?' | ';' | ':'
    )
}
fn stop(c: char) -> bool {
    matches!(
        c,
        '的' | '了'
            | '吗'
            | '呢'
            | '吧'
            | '啊'
            | '呀'
            | '是'
            | '在'
            | '有'
            | '和'
            | '就'
            | '都'
            | '也'
            | '还'
            | '这'
            | '那'
            | '我'
            | '你'
            | '他'
            | '她'
            | '它'
            | '们'
            | '个'
            | '一'
            | '不'
            | '要'
            | '会'
            | '能'
            | '把'
            | '被'
            | '让'
            | '给'
            | '对'
            | '与'
            | '及'
            | '或'
            | '但'
            | '而'
            | '且'
            | 'a'
            | 'i'
    )
}

fn space(c: char) -> bool {
    // CPython str.isspace() also includes four ASCII separators.
    c.is_whitespace() || ('\x1c'..='\x1f').contains(&c)
}

fn echo(query: &str, lower_reply: &str) -> f64 {
    let available = (lower_reply.len() > 96).then(|| lower_reply.chars().collect::<HashSet<_>>());
    let mut hits = 0_usize;
    let mut total = 0_usize;
    for c in query
        .chars()
        .filter(|&c| !space(c) && !punct(c) && !stop(c))
    {
        total += 1;
        hits += usize::from(
            available
                .as_ref()
                .map_or_else(|| lower_reply.contains(c), |set| set.contains(&c)),
        );
    }
    if total == 0 {
        1.0
    } else {
        hits as f64 / total as f64
    }
}

fn pairs(s: &str) -> HashSet<(char, char)> {
    let mut chars = s
        .chars()
        .filter(|&c| !space(c) && !punct(c) && !"\"'()（）".contains(c));
    let mut prev = chars.next();
    chars
        .filter_map(|c| prev.replace(c).map(|a| (a, c)))
        .collect()
}

fn overlap(reply: &str, previous: &[&str]) -> f64 {
    if previous.is_empty() {
        return 0.0;
    }
    let current = pairs(reply);
    if current.is_empty() {
        return 0.0;
    }
    let best = previous
        .iter()
        .map(|s| current.intersection(&pairs(s)).count())
        .max()
        .unwrap_or(0);
    best as f64 / current.len() as f64
}

fn bounded(size: usize) -> PyResult<()> {
    if size > LIMIT {
        Err(PyValueError::new_err("text limit exceeded"))
    } else {
        Ok(())
    }
}

// CPython keeps responsibility for Unicode lowercasing and final rounding.
#[pyfunction]
fn echo_score(query: &str, lower_reply: &str) -> PyResult<f64> {
    bounded(query.len().saturating_add(lower_reply.len()))?;
    Ok(echo(query, lower_reply))
}

#[pyfunction]
fn history_score(reply: &str, history: &Bound<'_, PyList>) -> PyResult<f64> {
    bounded(reply.len())?;
    let mut remaining = LIMIT - reply.len();
    let n = history.len();
    let mut recent = Vec::with_capacity(3);
    for i in n.saturating_sub(3)..n {
        let value = history.get_item(i)?.cast_into_exact::<PyString>()?;
        remaining = remaining
            .checked_sub(value.to_str()?.len())
            .ok_or_else(|| PyValueError::new_err("history limit exceeded"))?;
        recent.push(value);
    }
    let previous = recent
        .iter()
        .map(|s| s.to_str())
        .collect::<PyResult<Vec<_>>>()?;
    Ok(overlap(reply, &previous))
}

#[pymodule]
fn cgk_metrics(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("API_VERSION", 1)?;
    m.add_class::<EventIndex>()?;
    m.add_function(wrap_pyfunction!(echo_score, m)?)?;
    m.add_function(wrap_pyfunction!(history_score, m)?)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn short_and_long() {
        for n in [1, 96, 97, 4000] {
            assert_eq!(echo("zxy", &"z".repeat(n)), 1. / 3.);
        }
    }
    #[test]
    fn chinese() {
        assert_eq!(echo("的！雪雪山", "雪"), 2. / 3.);
        assert_eq!(overlap("大，雪山", &["雪山"]), 0.5);
    }
    #[test]
    fn empty() {
        assert_eq!(echo("", ""), 1.);
        assert_eq!(overlap("x", &["x"]), 0.);
    }
}

/// Incremental read index. The signed Python store owns durability and verification.
#[pyclass]
#[derive(Default)]
struct EventIndex {
    positions: std::collections::HashMap<String, Vec<usize>>,
    size: usize,
}
#[pymethods]
impl EventIndex {
    #[new]
    fn new() -> Self {
        Self::default()
    }
    fn append(&mut self, kind: String, offset: usize) -> PyResult<()> {
        if offset != self.size || offset >= 1_048_576 || kind.len() > 4096 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "index offset or limit",
            ));
        }
        self.positions.entry(kind).or_default().push(offset);
        self.size += 1;
        Ok(())
    }
    fn count(&self, kind: &str) -> usize {
        self.positions.get(kind).map_or(0, Vec::len)
    }
    fn positions(&self, kind: &str) -> Vec<usize> {
        self.positions.get(kind).cloned().unwrap_or_default()
    }
}
