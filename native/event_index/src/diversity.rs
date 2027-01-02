use std::collections::{HashMap, HashSet};
pub type Metrics = (Vec<usize>, usize, usize, usize);
pub fn measure(tokens: &[&str], order: usize) -> crate::ContractResult<Metrics> {
    if tokens.len() > 1_048_576
        || !(1..=32).contains(&order)
        || tokens.iter().map(|s| s.len()).sum::<usize>() > 16 * 1024 * 1024
    {
        return Err("invalid token batch");
    }
    let mut dictionary = HashMap::new();
    let mut counts = Vec::new();
    let mut ids = Vec::with_capacity(tokens.len());
    let mut moves = 0u8;
    for &token in tokens {
        let id = *dictionary.entry(token).or_insert_with(|| {
            moves |= match token {
                "what" | "why" | "how" | "which" | "when" | "where" | "吗" | "呢" | "什么"
                | "怎么" => 1,
                "and" | "also" | "而且" | "也" | "另外" => 2,
                "but" | "however" | "不过" | "但是" => 4,
                "though" | "although" | "虽然" | "尽管" => 8,
                _ => 0,
            };
            counts.push(0);
            counts.len() - 1
        });
        ids.push(id);
        counts[id] += 1;
    }
    let distinct = |n| ids.windows(n).collect::<HashSet<_>>().len();
    let tri = distinct(3);
    Ok((
        counts,
        tri,
        if order == 3 { tri } else { distinct(order) },
        moves.count_ones() as usize,
    ))
}
#[test]
fn repeated_ngrams() {
    assert_eq!(
        measure(&["why", "也", "why", "也", "why"], 2).unwrap(),
        (vec![3, 2], 2, 2, 2)
    );
    assert!(measure(&[], 0).is_err());
}
