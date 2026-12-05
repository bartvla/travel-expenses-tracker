import { useCallback, useEffect, useState } from 'react'
import { createTrip, listAlerts, listTrips } from './api.js'
import AlertsView from './components/AlertsView.jsx'
import TripCard from './components/TripCard.jsx'
import TripDetails from './components/TripDetails.jsx'
import TripForm from './components/TripForm.jsx'

function App() {
  const [trips, setTrips] = useState([])
  const [selectedTrip, setSelectedTrip] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [formOpen, setFormOpen] = useState(false)
  const [alertsOpen, setAlertsOpen] = useState(false)
  const [openAlertCount, setOpenAlertCount] = useState(0)

  const loadTrips = useCallback(async () => {
    setLoading(true)
    setError(null)

    try {
      setTrips(await listTrips())
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Brak polaczenia z API')
    } finally {
      setLoading(false)
    }
  }, [])

  /** Licznik w pasku gornym. Blad tutaj nie moze zepsuc reszty ekranu. */
  const loadAlertCount = useCallback(async () => {
    try {
      setOpenAlertCount((await listAlerts({ openOnly: true })).length)
    } catch {
      setOpenAlertCount(0)
    }
  }, [])

  useEffect(() => {
    void loadTrips()
    void loadAlertCount()
  }, [loadTrips, loadAlertCount])

  /** Po zapisie zamykamy formularz i pobieramy liste jeszcze raz z backendu. */
  async function handleCreate(payload) {
    await createTrip(payload)
    setFormOpen(false)
    await loadTrips()
  }

  function handleSelectTrip(trip) {
    setFormOpen(false)
    setSelectedTrip(trip)
  }

  function handleBackToTrips() {
    setFormOpen(false)
    setAlertsOpen(false)
    setSelectedTrip(null)
  }

  /** Wejscie na ekran alertow odswieza licznik - wydatki mogly go zmienic. */
  function handleShowAlerts() {
    setFormOpen(false)
    setAlertsOpen(true)
    void loadAlertCount()
  }

  return (
    <>
      <header className="topbar">
        <span
          className="brand"
          onClick={handleBackToTrips}
          style={{ cursor: 'pointer' }}
        >
          Travel Expenses Tracker
        </span>

        <nav className="topbar-actions">
          <button
            type="button"
            className={alertsOpen ? undefined : 'button-ghost'}
            onClick={alertsOpen ? handleBackToTrips : handleShowAlerts}
          >
            Alerty{openAlertCount > 0 && ` (${openAlertCount})`}
          </button>

          {!alertsOpen && (
            <button type="button" onClick={() => setFormOpen((open) => !open)}>
              {formOpen
                ? 'Zamknij'
                : selectedTrip
                  ? '+ Nowy wydatek'
                  : '+ Nowa podroz'}
            </button>
          )}
        </nav>
      </header>

      <main>
        {alertsOpen ? (
          <AlertsView onCountChange={loadAlertCount} />
        ) : selectedTrip ? (
          <TripDetails
            trip={selectedTrip}
            formOpen={formOpen}
            onCloseForm={() => setFormOpen(false)}
            onBack={handleBackToTrips}
            onExpenseSaved={loadAlertCount}
          />
        ) : (
          <>
            {formOpen && (
              <TripForm
                onSubmit={handleCreate}
                onCancel={() => setFormOpen(false)}
              />
            )}

            {loading && <p className="muted">Wczytywanie...</p>}
            {error && <p className="error">{error}</p>}

            {!loading && !error && trips.length === 0 && (
              <p className="muted">Brak podrozy. Dodaj pierwsza.</p>
            )}

            {trips.length > 0 && (
              <ul className="list">
                {trips.map((trip) => (
                  <TripCard
                    key={trip.id}
                    trip={trip}
                    onSelect={handleSelectTrip}
                  />
                ))}
              </ul>
            )}
          </>
        )}
      </main>
    </>
  )
}

export default App
