// A step after deferral updates the checkpoint but does not revoke the deferral.
pub type Run = (usize, usize, Option<usize>, Option<usize>);
pub fn replay(ids: &[&str], flags: &[u8]) -> crate::ContractResult<Vec<Run>> {
    if ids.len() > 1_048_576 || ids.len() != flags.len() {
        return Err("reasoning row limit");
    }
    let mut positions = std::collections::HashMap::new();
    let mut runs = Vec::<Run>::new();
    for (i, (id, deferred)) in ids.iter().zip(flags).enumerate() {
        if id.len() > 4096 || *deferred > 1 {
            return Err("reasoning identifier limit");
        }
        let pos = *positions.entry(id).or_insert_with(|| {
            runs.push((i, 0, None, None));
            runs.len() - 1
        });
        let (_, steps, last, delay) = &mut runs[pos];
        if *deferred == 1 {
            *delay = Some(i);
        } else {
            *steps += 1;
            *last = Some(i);
        }
    }
    Ok(runs)
}

#[test]
fn interleaved_runs() {
    let ids = ["B", "A", "B", "A", "B"];
    assert_eq!(
        replay(&ids, &[1, 1, 0, 1, 0]).unwrap(),
        [(0, 2, Some(4), Some(0)), (1, 0, None, Some(3))]
    );
    assert!(replay(&[&"a".repeat(4097)], &[1]).is_err());
    assert!(replay(&["B"], &[2]).is_err());
    assert!(replay(&ids, &[]).is_err());
}
