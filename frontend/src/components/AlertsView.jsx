import { useCallback, useEffect, useState } from 'react'
import { acknowledgeAlert, listAlerts } from '../api.js'
import AlertCard from './AlertCard.jsx'

/** Trzeci ekran: alerty wykryte przez reguly progowe backendu. */
function AlertsView({ onCountChange }) {
  const [alerts, setAlerts] = useState([])
  const [openOnly, setOpenOnly] = useState(true)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [busyId, setBusyId] = useState(null)

  const loadAlerts = useCallback(async () => {
    setLoading(true)
    setError(null)

    try {
      setAlerts(await listAlerts({ openOnly }))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Brak polaczenia z API')
    } finally {
      setLoading(false)
    }
  }, [openOnly])

  useEffect(() => {
    void loadAlerts()
  }, [loadAlerts])

  /** Po potwierdzeniu odswiezamy liste i licznik w pasku gornym. */
  async function handleAcknowledge(alertId) {
    setBusyId(alertId)

    try {
      await acknowledgeAlert(alertId)
      await loadAlerts()
      await onCountChange()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Nie udalo sie potwierdzic')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <>
      <div className="toolbar">
        <h1 className="screen-title">Alerty</h1>
        <label className="toggle">
          <input
            type="checkbox"
            checked={openOnly}
            onChange={(event) => setOpenOnly(event.target.checked)}
          />
          tylko otwarte
        </label>
      </div>

      {loading && <p className="muted">Wczytywanie...</p>}
      {error && <p className="error">{error}</p>}

      {!loading && !error && alerts.length === 0 && (
        <p className="muted">
          {openOnly ? 'Brak otwartych alertow.' : 'Brak alertow.'}
        </p>
      )}

      {alerts.length > 0 && (
        <ul className="list">
          {alerts.map((alert) => (
            <AlertCard
              key={alert.id}
              alert={alert}
              busy={busyId === alert.id}
              onAcknowledge={handleAcknowledge}
            />
          ))}
        </ul>
      )}
    </>
  )
}

export default AlertsView
