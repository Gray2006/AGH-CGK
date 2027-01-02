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

fn pairs(s: &str) -> impl Iterator<Item = (char, char)> + '_ {
    let mut chars = s
        .chars()
        .filter(|&c| !space(c) && !punct(c) && !"\"'()（）".contains(c));
    let mut prev = chars.next();
    chars.filter_map(move |c| prev.replace(c).map(|a| (a, c)))
}

fn overlap(reply: &str, previous: &[&str]) -> f64 {
    if previous.is_empty() {
        return 0.0;
    }
    // One generation tag per distinct reply pair; never allocate a set per history.
    let mut current: std::collections::HashMap<_, usize> =
        pairs(reply).map(|pair| (pair, 0)).collect();
    if current.is_empty() {
        return 0.;
    }
    let mut best = 0;
    for (idx, text) in previous.iter().enumerate() {
        let mut count = 0;
        for pair in pairs(text) {
            if let Some(tag) = current.get_mut(&pair) {
                if *tag != idx + 1 {
                    *tag = idx + 1;
                    count += 1;
                    if count == current.len() {
                        return 1.;
                    }
                }
            }
        }
        best = best.max(count);
    }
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
    m.add_function(wrap_pyfunction!(diversity_counts, m)?)?;
    m.add_function(wrap_pyfunction!(reasoning_replay, m)?)?;
    m.add_function(wrap_pyfunction!(memory_replay, m)?)?;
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
struct EventIndex(event_index::EventIndex);
#[pymethods]
impl EventIndex {
    #[new]
    fn new() -> Self {
        Self(event_index::EventIndex::default())
    }
    fn append(&mut self, kind: String, offset: usize) -> PyResult<()> {
        self.0.append(kind, offset).map_err(PyValueError::new_err)
    }
    fn prepare(&mut self, kind: String, offset: usize) -> PyResult<()> {
        self.0.prepare(kind, offset).map_err(PyValueError::new_err)
    }
    fn commit(&mut self, offset: usize) -> PyResult<()> {
        self.0.commit(offset).map_err(PyValueError::new_err)
    }
    fn abort(&mut self) {
        self.0.abort()
    }
    fn count(&self, kind: &str) -> usize {
        self.0.count(kind)
    }
    fn positions(&self, kind: &str) -> Vec<usize> {
        self.0.positions(kind)
    }
}

// Input contains only previously verified events. Keep first-seen order and
// materialize only the latest payload position, never unsigned text.
type MemorySummary = (Vec<(usize, usize)>, Vec<(usize, usize, usize)>);
#[pyfunction]
fn memory_replay(rows: Vec<(String, u8)>) -> PyResult<MemorySummary> {
    use std::collections::HashMap;
    if rows.len() > 1_048_576 || rows.iter().any(|(id, k)| id.len() > 4096 || *k > 2) {
        return Err(PyValueError::new_err("invalid memory event"));
    }
    let mut writes = HashMap::new();
    let mut reads = HashMap::new();
    let mut versions = Vec::<(usize, usize)>::new();
    let mut counters = Vec::<(usize, usize, usize)>::new();
    for (i, (id, kind)) in rows.iter().enumerate() {
        if *kind == 0 {
            let idx = *writes.entry(id).or_insert_with(|| {
                versions.push((i, 0));
                versions.len() - 1
            });
            versions[idx] = (i, versions[idx].1 + 1);
        } else {
            let idx = *reads.entry(id).or_insert_with(|| {
                counters.push((i, 0, 0));
                counters.len() - 1
            });
            if *kind == 1 {
                counters[idx].1 += 1;
            } else {
                counters[idx].2 += 1;
            }
        }
    }
    Ok((versions, counters))
}

#[pyfunction]
fn reasoning_replay(
    ids: &Bound<'_, PyList>,
    flags: &[u8],
) -> PyResult<Vec<event_index::reasoning::Run>> {
    if ids.len() != flags.len() || ids.len() > 1_048_576 {
        return Err(PyValueError::new_err("invalid reasoning batch"));
    }
    let held = ids
        .iter()
        .map(|id| id.cast_into_exact::<PyString>())
        .collect::<Result<Vec<_>, _>>()?;
    let keys = held
        .iter()
        .map(|id| id.to_str())
        .collect::<PyResult<Vec<_>>>()?;
    event_index::reasoning::replay(&keys, flags).map_err(PyValueError::new_err)
}

#[pyfunction]
fn diversity_counts(
    tokens: &Bound<'_, PyList>,
    order: usize,
) -> PyResult<event_index::diversity::Metrics> {
    if tokens.len() > 1_048_576 {
        return Err(PyValueError::new_err("token limit"));
    }
    let held = tokens
        .iter()
        .map(|t| t.cast_into_exact::<PyString>())
        .collect::<Result<Vec<_>, _>>()?;
    let keys = held
        .iter()
        .map(|t| t.to_str())
        .collect::<PyResult<Vec<_>>>()?;
    event_index::diversity::measure(&keys, order).map_err(PyValueError::new_err)
}
