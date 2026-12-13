import type { ReadingType } from './client'

// Altı ölçüm türünün Türkçe adları (ReadingType, db/schema.sql ENUM ile birebir aynı).
export const READING_LABELS: Record<ReadingType, string> = {
  GLUCOSE: 'Kan şekeri',
  BP: 'Tansiyon',
  HEART_RATE: 'Nabız',
  SPO2: 'SpO₂',
  TEMPERATURE: 'Vücut ısısı',
  WEIGHT: 'Kilo',
}

export const READING_ORDER: ReadingType[] = ['GLUCOSE', 'BP', 'HEART_RATE', 'SPO2', 'TEMPERATURE', 'WEIGHT']
