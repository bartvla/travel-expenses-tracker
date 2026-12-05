/** Nazwy regul po polsku - w API sa jako kody (budget_exceeded itd.). */
const RULE_LABELS = {
  budget_warning: 'Budzet na ukonczeniu',
  budget_exceeded: 'Budzet przekroczony',
  large_expense: 'Duzy wydatek',
  daily_spike: 'Skok wydatkow w jednym dniu',
}

function formatMoment(value) {
  return new Date(value).toLocaleString('pl-PL')
}

/** Jeden alert. Otwarty da sie potwierdzic, potwierdzony pokazuje date. */
function AlertCard({ alert, onAcknowledge, busy }) {
  const isOpen = alert.acknowledged_at === null

  return (
    <li className={isOpen ? 'card alert-open' : 'card alert-done'}>
      <div className="card-head">
        <h2>{RULE_LABELS[alert.rule] ?? alert.rule}</h2>
        <span className="badge">{alert.severity}</span>
      </div>

      <p className="notes">{alert.message}</p>

      <p className="meta">
        <span>zmierzono {alert.observed_value}</span>
        <span>prog {alert.threshold_value}</span>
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
