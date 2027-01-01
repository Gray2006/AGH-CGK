//! Versioned, bounded binary transport for a long-lived experimental worker.
//! A malformed frame terminates the worker, and the host may use its baseline.
use cgk_quality_kernel::{evaluate, MAX_PREVIOUS, MAX_TEXT_BYTES};
use std::io::{self, Read, Write, BufReader, BufWriter};

fn read_str<R: Read>(rd: &mut R) -> io::Result<String> {
    let mut raw = [0; 4];
    rd.read_exact(&mut raw)?;
    let n = u32::from_le_bytes(raw) as usize;
    if n > MAX_TEXT_BYTES {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "text exceeds bound"));
    }
    let mut data = vec![0; n];
    rd.read_exact(&mut data)?;
    String::from_utf8(data).map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "invalid UTF-8"))
}

fn run<R: Read, W: Write>(rd: &mut R, wr: &mut W) -> io::Result<()> {
    loop {
        let mut header = [0; 1];
        if rd.read(&mut header)? == 0 { return Ok(()); }
        if header != [1] {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "unknown protocol"));
        }
        let q = read_str(rd)?;
        let lower = read_str(rd)?;
        let reply = read_str(rd)?;
        rd.read_exact(&mut header)?;
        if header[0] as usize > MAX_PREVIOUS {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "too many previous"));
        }
        let texts = (0..header[0]).map(|_| read_str(rd)).collect::<io::Result<Vec<_>>>()?;
        let prior: Vec<&str> = texts.iter().map(String::as_str).collect();
        let value = evaluate(&q, &lower, &reply, &prior)
            .map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "invalid request"))?;
        wr.write_all(&value.echo.to_le_bytes())?;
        wr.write_all(&value.overlap.to_le_bytes())?;
        wr.flush()?;
    }
}
fn main() -> io::Result<()> {
    run(&mut BufReader::new(io::stdin().lock()), &mut BufWriter::new(io::stdout().lock()))
}
