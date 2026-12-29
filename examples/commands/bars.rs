//! Draw a small SVG from a two-column file of labels and positive integers.
//! No Cargo project or external dependencies required.
use std::{env, fmt::Write, fs};

fn escape(s: &str) -> String {
    s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;")
}

fn main() -> Result<(), String> {
    let mut args = env::args().skip(1);
    let input = args.next().ok_or("Expected a file with label,value rows")?;
    let mut title = "Weekly orders".to_owned();
    let mut color = "#3659eb".to_owned();
    let mut output = "chart.svg".to_owned();
    while let Some(option) = args.next() {
        let value = args.next().ok_or("Missing option value")?;
        match option.as_str() {
            "--title" => title = value,
            "--color" => color = value,
            "--output" => output = value,
            _ => return Err(format!("Unknown option {option}")),
        }
    }
    if color.len() != 7 || !color.starts_with('#') || !color[1..].bytes().all(|c| c.is_ascii_hexdigit()) {
        return Err("Expected a six-digit hex color".into());
    }

    let text = fs::read_to_string(input).map_err(|e| e.to_string())?;
    let mut rows = Vec::new();
    for row in text.lines().skip(1).filter(|s| !s.trim().is_empty()) {
        let (label, value) = row.split_once(',').ok_or("Expected label,value")?;
        let count = value.trim().parse::<u32>().map_err(|_| "Use whole numbers")?;
        rows.push((escape(label.trim()), count));
        if rows.len() > 10 {
            return Err("Use at most 10 rows".into());
        }
    }
    let max = rows.iter().map(|r| r.1).max().ok_or("No data rows")?.max(1);
    let width = 600 / rows.len();
    let mut svg = format!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" width="680" height="392" viewBox="0 0 680 392">
<rect width="100%" height="100%" rx="16" fill="white"/>
<g font-family="system-ui,sans-serif" fill="rgb(29,37,57)">
<text x="40" y="54" font-size="26" font-weight="600">{}</text>
<path d="M40 110h600M40 178h600M40 246h600M40 314h600" stroke="rgb(227,231,243)"/>
<g text-anchor="middle" font-size="16">"#, escape(&title)
    );
    for (i, (label, value)) in rows.iter().enumerate() {
        let x = 40 + i * width + width / 2;
        let height = u64::from(*value) * 204 / u64::from(max);
        let top = 314 - height;
        let bar = (width * 3 / 5).min(68);
        writeln!(svg,
            r#"<rect x="{}" y="{top}" width="{bar}" height="{height}" rx="6" fill="{color}"/>
<text x="{x}" y="{}" font-weight="600">{value}</text>
<text x="{x}" y="346" fill="rgb(90,100,122)">{label}</text>"#,
            x - bar / 2, top - 12
        ).unwrap();
    }
    svg.push_str("</g></g></svg>\n");
    fs::write(output, svg).map_err(|e| e.to_string())
}
