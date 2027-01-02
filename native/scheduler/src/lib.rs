//! Optional deterministic route ranking. No IO, model calls, or authority.
#[derive(Clone, Copy)]
#[repr(C)]
pub struct Row {
    pub tokens: u64,
    pub latency: u64,
    pub tier: u64,
    pub quality: u64,
    pub eligible: u64,
    pub name_rank: u64,
}

fn choose(rows: &[Row], minimum: u64, budget: u64, deadline: u64) -> Option<usize> {
    rows.iter().enumerate()
        .filter(|(_, r)| r.eligible == 1 && r.quality >= minimum &&
                r.tokens <= budget && r.latency <= deadline)
        .min_by_key(|(_, r)| (r.tokens, r.latency, r.tier, 10000 - r.quality, r.name_rank))
        .map(|(i, _)| i)
}

#[no_mangle]
pub extern "C" fn cgk_scheduler_abi_version() -> u32 { 1 }

/// # Safety
/// Caller must provide an aligned array of `count` initialized Row values,
/// valid for the duration of this call. The input is never modified.
#[no_mangle]
pub unsafe extern "C" fn cgk_choose(
    ptr: *const Row, count: usize, minimum: u64, budget: u64, deadline: u64,
) -> i64 {
    if count == 0 { return -1; }
    if ptr.is_null() || count > 1_000_000 || minimum > 10000 { return -2; }
    let rows = unsafe { std::slice::from_raw_parts(ptr, count) };
    if rows.iter().any(|r| r.quality > 10000 || r.tier > 3 || r.eligible > 1 ||
                    (r.tier == 0 && r.tokens != 0)) { return -2; }
    choose(rows, minimum, budget, deadline).map_or(-1, |i| i as i64)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn r(tokens: u64, quality: u64, eligible: u64, rank: u64) -> Row {
        Row { tokens, latency: 10, tier: 1, quality, eligible, name_rank: rank }
    }
    #[test]
    fn quality_before_cost() {
        let a = [r(1, 5000, 1, 0), r(2, 9000, 1, 1), r(1, 9500, 0, 2)];
        assert_eq!(choose(&a, 8000, 2, 10), Some(1));
        assert_eq!(choose(&a, 8000, 1, 10), None);
    }
    #[test]
    fn tie_name_rank() {
        assert_eq!(choose(&[r(2,9000,1,8),r(2,9000,1,1)],9000,2,10),Some(1));
    }
    #[test]
    fn unsupported_rows_rejected() {
        let a = [r(1,10001,1,0)];
        assert_eq!(unsafe {cgk_choose(a.as_ptr(),1,0,1,10)}, -2);
        assert_eq!(unsafe {cgk_choose(std::ptr::null(),1,0,1,10)}, -2);
        assert_eq!(unsafe {cgk_choose(std::ptr::null(),0,0,1,10)}, -1);
    }
}
