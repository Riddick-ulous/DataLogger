use mdfr_core::blocks::cn_block::CnDataType;
use mdfr_core::compress::CompressionAlgorithm;
use mdfr_core::logger::{DataLayout, Logger, LoggerBuilder};
use mdfr_core::time::ManualClock;
use std::time::Instant;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = std::env::args().nth(1).ok_or("missing output file")?;
    let start = Instant::now();
    let mut builder = LoggerBuilder::new(DataLayout::Sorted, CompressionAlgorithm::NoCompression);
    let group = builder.add_group("RustScreen");
    builder.add_channel(group, "Signal.Rust", CnDataType::FloatLE, 64)?;
    builder.add_channel(group, "Signal.Rust.Quality", CnDataType::UIntLE, 8)?;
    let file = std::fs::File::create(path)?;
    let mut logger = Logger::start(builder.build()?, file, ManualClock::new(0.0005, 1))?;
    for i in 0..4000u32 {
        let mut frame = [0; 9];
        frame[..8].copy_from_slice(&(f64::from(i) / 8.0).to_le_bytes());
        frame[8] = if i % 8 == 0 { 9 } else { 1 };
        logger.push_payload(group, &frame)?;
    }
    let (writer, _) = logger.close()?;
    writer.sync_all()?;
    println!("{{\"values\":4000,\"setup_through_file_sync_s\":{}}}", start.elapsed().as_secs_f64());
    Ok(())
}
