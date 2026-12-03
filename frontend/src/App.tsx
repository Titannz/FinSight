import { usePaymentRiskController } from './controllers/usePaymentRiskController'
import type { PaymentRiskService } from './services/paymentRiskService'
import { PaymentRiskForm } from './views/form/PaymentRiskForm'
import { AppShell } from './views/layout/AppShell'
import { EngineStatus } from './views/layout/EngineStatus'
import { ResultPanel } from './views/result/ResultPanel'

interface AppProps {
  /** Replaces the HTTP service (tests). */
  service?: PaymentRiskService
}

export default function App({ service }: AppProps) {
  const c = usePaymentRiskController(service)
  return (
    <AppShell status={<EngineStatus engine={c.engine} onRetry={c.retryEngine} />}>
      <PaymentRiskForm
        form={c.form}
        fieldErrors={c.fieldErrors}
        maxDate={c.maxDate}
        scenarios={c.scenarios}
        isSubmitting={c.isSubmitting}
        needsBalance={c.needsBalance}
        balanceFocusRequest={c.balanceFocusRequest}
        onFieldChange={c.updateField}
        onSubmit={c.submit}
        onScenario={c.applyScenario}
      />
      <ResultPanel
        status={c.resultStatus}
        error={c.error}
        view={c.view}
        canSelectLatestDate={c.maxDate !== null}
        onEnterBalance={c.requestBalanceInput}
        onSelectLatestDate={c.selectLatestDate}
      />
    </AppShell>
  )
}
