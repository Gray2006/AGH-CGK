//! Optional CPython adapter: no application state, no unsafe code in this crate.
use cgk_quality_kernel::{evaluate, MAX_PREVIOUS, MAX_TEXT_BYTES};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyList, PyString};

// Bound the Python character count before preparing UTF-8 and then the exact
// byte count, including case-expanded text. Surrogates are refused by to_str().
fn checked_text<'a>(text: &'a Bound<'_, PyString>) -> PyResult<&'a str> {
    if text.len()? > MAX_TEXT_BYTES {
        return Err(PyValueError::new_err("text exceeds bound"));
    }
    let value = text.to_str()?;
    if value.len() > MAX_TEXT_BYTES {
        return Err(PyValueError::new_err("text exceeds byte bound"));
    }
    Ok(value)
}

#[pyfunction]
fn measure(
    query: &Bound<'_, PyString>,
    lower_reply: &Bound<'_, PyString>,
    reply: &Bound<'_, PyString>,
    previous: &Bound<'_, PyList>,
) -> PyResult<(f64, f64)> {
    if previous.len() > MAX_PREVIOUS {
        return Err(PyValueError::new_err("too many prior texts"));
    }
    let query = checked_text(query)?;
    let lower_reply = checked_text(lower_reply)?;
    let reply = checked_text(reply)?;
    let items = previous.iter().collect::<Vec<_>>();
    let mut prior = Vec::with_capacity(items.len());
    for item in &items {
        prior.push(checked_text(item.downcast::<PyString>()?)?);
    }
    let result = evaluate(query, lower_reply, reply, &prior)
        .map_err(|error| PyValueError::new_err(format!("invalid quality input: {error:?}")))?;
    Ok((result.echo, result.overlap))
}

#[pymodule]
fn _cgk_quality_native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("SCHEMA_VERSION", 1)?;
    module.add_function(wrap_pyfunction!(measure, module)?)?;
    Ok(())
}
