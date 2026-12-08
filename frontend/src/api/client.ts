// Backend ile konuşan tek yer. Diğer sayfalar isteklerini buradan yapar.
// Giriş (DC-03) eklenince JWT token burada isteğe eklenecek.

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(`/api${path}`)
  if (!response.ok) {
    throw new Error(`İstek başarısız: ${response.status}`)
  }
  return response.json() as Promise<T>
}

export type HealthResponse = {
  status: string
  database: 'ok' | 'unreachable'
}
