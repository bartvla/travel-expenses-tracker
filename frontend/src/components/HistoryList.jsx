import { useEffect, useState } from 'react'
import { getTripHistory } from '../api.js'

const ACTIONS = { create: 'dodano', update: 'zmieniono', delete: 'usunieto' }
const ENTITIES = { trip: 'podroz', expense: 'wydatek', alert: 'alert' }

function show(value) {
  return value === null ? '—' : String(value)
}

/**
 * Historia zmian podrozy: kto, kiedy i co zmienil - w samej podrozy, jej
 * wydatkach i alertach. refreshKey zmienia sie po kazdej zmianie danych na
 * ekranie, co wymusza ponowne wczytanie listy.
 */
function HistoryList({ tripId, refreshKey }) {
  const [entries, setEntries] = useState([])
  const [error, setError] = useState(null)

  useEffect(() => {
    getTripHistory(tripId)
      .then(setEntries)
      .catch((caught) => setError(caught.message))
  }, [tripId, refreshKey])

  if (error) {
    return <p className="error">{error}</p>
  }
  if (entries.length === 0) {
    return <p className="muted">Brak zmian w historii.</p>
  }

  return (
    <ul className="list">
      {entries.map((entry) => (
        <li key={entry.id} className="card">
          <div className="card-head">
            <h2>
              {ACTIONS[entry.action]} {ENTITIES[entry.entity_type]} #{entry.entity_id}
            </h2>
            <span className="meta">
              {entry.changed_by}, {new Date(entry.changed_at).toLocaleString('pl-PL')}
            </span>
          </div>
          <ul className="notes">
            {Object.entries(entry.changes).map(([field, change]) => (
              <li key={field}>
                {field}: {show(change.old)} → {show(change.new)}
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  )
}

export default HistoryList
