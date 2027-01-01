//! Deterministic read-only count kernel. Python owns casefold/word segmentation,
//! floating-point scoring, semantic encoder, DB state and recall policy.
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyList, PyString};
use std::collections::HashSet;

const MAX_ROWS: usize = 64;
const MAX_FOLDED_CHARS: usize = 600;
const MAX_FOLDED_UTF8_BYTES: usize = MAX_FOLDED_CHARS * 4;
type Pairs = HashSet<(char, char)>;

fn add_word(word: &str, out: &mut Pairs) -> usize {
    let mut prev = None;
    let mut count = 0;
    for c in word.chars() {
        if let Some(p) = prev {
            out.insert((p, c));
        }
        prev = Some(c);
        count += 1;
    }
    count
}

fn pairs(words: &Bound<'_, PyList>) -> PyResult<Pairs> {
    if words.len() > MAX_FOLDED_CHARS {
        return Err(PyValueError::new_err("too many words"));
    }
    let mut pairs = Pairs::new();
    let (mut chars, mut bytes) = (0usize, 0usize);
    for item in words.iter() {
        let text = item.downcast::<PyString>()?;
        if text.len()? > MAX_FOLDED_CHARS {
            return Err(PyValueError::new_err("word too long"));
        }
        let word = text.to_str()?;
        bytes += word.len();
        // Both bounds are checked before returning counts; input collections
        // themselves are bounded before allocation.
        if bytes > MAX_FOLDED_UTF8_BYTES {
            return Err(PyValueError::new_err("UTF-8 byte bound exceeded"));
        }
        chars += add_word(word, &mut pairs);
        if chars > MAX_FOLDED_CHARS {
            return Err(PyValueError::new_err("character bound exceeded"));
        }
    }
    Ok(pairs)
}

#[pyfunction]
fn counts(query_words: &Bound<'_, PyList>, rows: &Bound<'_, PyList>) -> PyResult<(usize, Vec<usize>)> {
    if rows.len() > MAX_ROWS {
        return Err(PyValueError::new_err("too many rows"));
    }
    let q = pairs(query_words)?;
    let mut result = Vec::with_capacity(rows.len());
    for row in rows.iter() {
        let body = pairs(row.downcast::<PyList>()?)?;
        result.push(q.intersection(&body).count());
    }
    Ok((q.len(), result))
}

#[pymodule]
fn _cgk_memory_native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("SCHEMA_VERSION", 1)?;
    module.add_function(wrap_pyfunction!(counts, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn codepoints_unique_and_no_cross_word() {
        let mut result = Pairs::new();
        assert_eq!(add_word("甲乙甲乙😀", &mut result), 5);
        assert_eq!(add_word("𠀀😀", &mut result), 2);
        assert_eq!(result.len(), 4);
        assert!(!result.contains(&('😀', '𠀀')));
    }
    #[test]
    fn empty_or_single_codepoint_has_no_pair() {
        let mut result = Pairs::new();
        assert_eq!(add_word("", &mut result), 0);
        assert_eq!(add_word("é", &mut result), 1);
        assert!(result.is_empty());
    }
}
