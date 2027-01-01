// Parametre yoksa menüden girişte ilk hasta seçilebilir. Kart bağlantısında ise
// seçilen hasta, bağlantıdaki tek ve geçerli kimlikle birebir eşleşmeli.
export function matchesPatientLink(search: string, patientId: number): boolean {
  const ids = new URLSearchParams(search).getAll('hasta')
  return ids.length === 0 || (ids.length === 1 && ids[0] === String(patientId))
}
