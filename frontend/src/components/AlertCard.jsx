function formatMoment(value) {
  return new Date(value).toLocaleString('pl-PL')
}

/** Jeden alert. Otwarty da sie potwierdzic, potwierdzony pokazuje date. */
function AlertCard({ alert, onAcknowledge, busy }) {
  const isOpen = alert.acknowledged_at === null

  return (
    <li className={isOpen ? 'card alert-open' : 'card alert-done'}>
      <p className="notes">{alert.message}</p>

      <p className="meta">
        <span>{formatMoment(alert.created_at)}</span>
      </p>

      {isOpen ? (
        <div className="form-actions">
          <button
            type="button"
            disabled={busy}
            onClick={() => onAcknowledge(alert.id)}
          >
            Potwierdz
          </button>
        </div>
      ) : (
        <p className="meta">
          <span>potwierdzony {formatMoment(alert.acknowledged_at)}</span>
        </p>
      )}
    </li>
  )
}

export default AlertCard
