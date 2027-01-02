#![forbid(unsafe_code)]
pub mod diversity;
pub mod reasoning;
pub type ContractResult<T> = Result<T, &'static str>;

#[derive(Default)]
pub struct EventIndex {
    positions: std::collections::HashMap<String, Vec<usize>>,
    size: usize,
    pending: Option<(String, usize)>,
}
impl EventIndex {
    pub fn new() -> Self {
        Self::default()
    }
    pub fn append(&mut self, kind: String, offset: usize) -> ContractResult<()> {
        self.prepare(kind, offset)?;
        self.commit(offset)
    }

    // Prepare may allocate but never publishes a position to readers.
    pub fn prepare(&mut self, kind: String, offset: usize) -> ContractResult<()> {
        if self.pending.is_some() || offset != self.size || offset >= 1_048_576 || kind.len() > 4096
        {
            return Err("busy, invalid index offset or limit");
        }
        self.pending = Some((kind, offset));
        Ok(())
    }

    pub fn commit(&mut self, offset: usize) -> ContractResult<()> {
        if self.pending.as_ref().map(|p| p.1) != Some(offset) {
            return Err("mismatched transaction");
        }
        if let Some((kind, pos)) = self.pending.take() {
            self.positions.entry(kind).or_default().push(pos);
            self.size += 1;
        }
        Ok(())
    }

    pub fn abort(&mut self) {
        self.pending = None;
    }

    pub fn count(&self, kind: &str) -> usize {
        self.positions.get(kind).map_or(0, Vec::len)
    }
    pub fn positions(&self, kind: &str) -> Vec<usize> {
        self.positions.get(kind).cloned().unwrap_or_default()
    }
}

#[test]
fn boundary_contract() {
    let mut index = EventIndex::new();
    for i in 0..10000 {
        index.prepare("entry".into(), i).unwrap();
        assert!(index.commit(i + 1).is_err());
        assert_eq!(index.count("entry"), i);
        index.abort();
        index.append("entry".into(), i).unwrap();
    }
    assert_eq!(index.positions("entry"), (0..10000).collect::<Vec<_>>());
}
