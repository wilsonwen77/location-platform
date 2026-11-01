export function CsvDownloadButton({ href, label = "下載 CSV" }: { href: string; label?: string }) {
  return <a className="button secondary" href={href} download>{label}</a>;
}
