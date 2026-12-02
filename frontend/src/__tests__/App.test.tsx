import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { EngineInfo, PaymentRiskRequestDto } from '../models/types'
import { ApiError } from '../services/apiClient'
import type { PaymentRiskService } from '../services/paymentRiskService'
import { normalizePaymentRisk } from '../services/responseNormalizer'
import artifact from './fixtures/payment_risk_artifact_unavailable.json'
import noBalance from './fixtures/payment_risk_balance_unavailable.json'
import short from './fixtures/payment_risk_insufficient_history.json'
import ok from './fixtures/payment_risk_ok.json'
import okCaller from './fixtures/payment_risk_ok_caller_balance.json'

const ENGINE_INFO: EngineInfo = {
  contractVersion: '0.2-proposed',
  currency: 'USD',
  dataEndDate: '2026-11-29',
  defaultMethod: 'xgboost',
  methods: ['xgboost', 'mean_4_same_weekday', 'last_week_same_weekday'],
  horizonDays: 7,
}

/** Recorded API response that the real engine returns for a request like this one. */
function recorded(request: PaymentRiskRequestDto): unknown {
  if (request.account_id === 'A00001058') return short.response
  if (request.account_id === 'A00000001')
    return request.current_balance === undefined ? noBalance.response : okCaller.response
  if (request.as_of_date < '2026-11-01') return artifact.response
  return ok.response
}

function setup(overrides: Partial<PaymentRiskService> = {}) {
  const service: PaymentRiskService = {
    getEngineInfo: vi.fn(async () => ENGINE_INFO),
    assess: vi.fn(async (request: PaymentRiskRequestDto) => normalizePaymentRisk(recorded(request))),
    ...overrides,
  }
  const user = userEvent.setup()
  render(<App service={service} />)
  return { service, user }
}

async function notice(status: string): Promise<HTMLElement> {
  const element = await screen.findByTestId('status-notice')
  expect(element).toHaveAttribute('data-status', status)
  return element
}

describe('payment-risk screen', () => {
  it('loads the engine info and defaults D to the last observed day', async () => {
    setup()
    expect(await screen.findByText('dữ liệu đến 29/11/2026')).toBeInTheDocument()
    expect(screen.getByLabelText('Ngày quyết định (D)')).toHaveValue('2026-11-29')
    expect(screen.getByLabelText('Ngày quyết định (D)')).toHaveAttribute('max', '2026-11-29')
    expect(screen.getByTestId('result-empty')).toBeInTheDocument()
  })

  it('ok: shows both probabilities, the balances, the chart and the table (J-5)', async () => {
    const { service, user } = setup()
    await screen.findByText('dữ liệu đến 29/11/2026')
    await user.click(screen.getByTestId('scenario-j5'))

    await notice('ok')
    expect(service.assess).toHaveBeenCalledWith(
      { account_id: 'A00000181', as_of_date: '2026-11-29', payment_amount: 500 },
      expect.any(AbortSignal),
    )
    expect(screen.getByTestId('result-request')).toHaveTextContent(
      'A00000181 · D = 29/11/2026 (Chủ nhật) · chi 500,00 USD',
    )
    expect(screen.getByTestId('opening-balance')).toHaveTextContent(
      '1.284,81 USD (từ dữ liệu, đã đối soát)',
    )
    expect(screen.getByTestId('prob-no-payment')).toHaveTextContent('0%')
    expect(screen.getByTestId('prob-with-payment')).toHaveTextContent('6,3%')
    expect(screen.getByTestId('risk-increase')).toHaveTextContent('+6,3 điểm %')
    expect(screen.getByTestId('balance-after-payment')).toHaveTextContent('784,81 USD')
    expect(await screen.findByTestId('balance-chart')).toBeInTheDocument()
    const table = screen.getByTestId('forecast-table')
    expect(within(table).getAllByRole('row')).toHaveLength(8)
    expect(within(table).getAllByRole('columnheader')).toHaveLength(5)
    expect(screen.getByTestId('forecast-total')).toHaveTextContent('+18,36 USD')
    expect(screen.queryByTestId('caveats')).not.toBeInTheDocument()
  })

  it('insufficient_history: explains the missing history and shows no numbers', async () => {
    const { user } = setup()
    await screen.findByText('dữ liệu đến 29/11/2026')
    await user.click(screen.getByTestId('scenario-short-history'))

    const element = await notice('insufficient_history')
    expect(element).toHaveTextContent('Chưa đủ lịch sử giao dịch')
    expect(element).toHaveTextContent('mới có 2 ngày lịch sử')
    expect(element).toHaveTextContent('cần ít nhất 28 ngày')
    expect(screen.queryByTestId('risk-summary')).not.toBeInTheDocument()
    expect(screen.queryByTestId('balance-chart')).not.toBeInTheDocument()
    expect(screen.queryByTestId('forecast-table')).not.toBeInTheDocument()
  })

  it('balance_unavailable: asks for the balance, then the caller balance gives the risk', async () => {
    const { service, user } = setup()
    await screen.findByText('dữ liệu đến 29/11/2026')
    await user.click(screen.getByTestId('scenario-needs-balance'))

    const element = await notice('balance_unavailable')
    expect(element).toHaveTextContent('Cần số dư hiện tại để tính rủi ro')
    expect(screen.queryByTestId('risk-summary')).not.toBeInTheDocument()
    const table = screen.getByTestId('forecast-table')
    expect(within(table).getAllByRole('columnheader')).toHaveLength(2)
    expect(screen.getByTestId('forecast-total')).toHaveTextContent('\u2212391,65 USD')
    const balance = screen.getByLabelText('Số dư hiện tại (USD, tùy chọn)')
    expect(balance).toHaveAccessibleDescription('Tài khoản này cần số dư bạn xác nhận để tính rủi ro.')

    await user.click(screen.getByTestId('enter-balance-btn'))
    expect(balance).toHaveFocus()
    await user.type(balance, '1000')
    await user.click(screen.getByTestId('submit-btn'))

    await waitFor(() => expect(screen.getByTestId('status-notice')).toHaveAttribute('data-status', 'ok'))
    expect(service.assess).toHaveBeenLastCalledWith(
      { account_id: 'A00000001', as_of_date: '2026-11-29', payment_amount: 500, current_balance: 1000 },
      expect.any(AbortSignal),
    )
    expect(screen.getByTestId('opening-balance')).toHaveTextContent('1.000,00 USD (do bạn nhập)')
    expect(screen.getByTestId('risk-summary')).toBeInTheDocument()
  })

  it('artifact_unavailable: explains the date limit and offers the latest day', async () => {
    const { service, user } = setup()
    await screen.findByText('dữ liệu đến 29/11/2026')
    await user.type(screen.getByLabelText('Mã tài khoản'), 'A00000181')
    const day = screen.getByLabelText('Ngày quyết định (D)')
    await user.clear(day)
    await user.type(day, '2026-10-11')
    await user.type(screen.getByLabelText('Số tiền định chi (USD)'), '500')
    await user.click(screen.getByTestId('submit-btn'))

    const element = await notice('artifact_unavailable')
    expect(element).toHaveTextContent('Mô hình chưa dùng được cho ngày này')
    expect(within(screen.getByTestId('caveats')).getAllByRole('listitem')).toHaveLength(2)

    await user.click(screen.getByTestId('latest-date-btn'))
    await waitFor(() => expect(screen.getByTestId('status-notice')).toHaveAttribute('data-status', 'ok'))
    expect(service.assess).toHaveBeenLastCalledWith(
      { account_id: 'A00000181', as_of_date: '2026-11-29', payment_amount: 500 },
      expect.any(AbortSignal),
    )
    expect(day).toHaveValue('2026-11-29')
  })

  it('validates the form before calling the API', async () => {
    const { service, user } = setup()
    await screen.findByText('dữ liệu đến 29/11/2026')
    await user.click(screen.getByTestId('submit-btn'))
    expect(screen.getByTestId('field-error-accountId')).toHaveTextContent('Nhập mã tài khoản.')
    expect(screen.getByTestId('field-error-paymentAmount')).toHaveTextContent('Nhập số tiền định chi.')

    const day = screen.getByLabelText('Ngày quyết định (D)')
    await user.clear(day)
    await user.type(day, '2026-12-01')
    await user.click(screen.getByTestId('submit-btn'))
    expect(screen.getByTestId('field-error-asOfDate')).toHaveTextContent('Dữ liệu chỉ có đến 29/11/2026.')
    expect(service.assess).not.toHaveBeenCalled()

    await user.type(screen.getByLabelText('Mã tài khoản'), 'A')
    expect(screen.queryByTestId('field-error-accountId')).not.toBeInTheDocument()
  })

  it('shows API errors without crashing', async () => {
    const assess = vi
      .fn<PaymentRiskService['assess']>()
      .mockRejectedValueOnce(
        new ApiError('http', 'as_of_date is after the last observed day 2026-11-29', { status: 400 }),
      )
      .mockRejectedValueOnce(new ApiError('network', 'Network error'))
    const { user } = setup({ assess })
    await screen.findByText('dữ liệu đến 29/11/2026')

    await user.click(screen.getByTestId('scenario-j5'))
    expect(await screen.findByTestId('result-error')).toHaveTextContent(
      'Yêu cầu không hợp lệ: as_of_date is after the last observed day 2026-11-29',
    )
    await user.click(screen.getByTestId('scenario-j5'))
    await waitFor(() =>
      expect(screen.getByTestId('result-error')).toHaveTextContent('Không kết nối được tới API'),
    )
  })

  it('lets the user retry when the API is down at startup', async () => {
    const getEngineInfo = vi
      .fn<PaymentRiskService['getEngineInfo']>()
      .mockRejectedValueOnce(new ApiError('network', 'Network error'))
      .mockResolvedValueOnce(ENGINE_INFO)
    const { user } = setup({ getEngineInfo })

    await waitFor(() =>
      expect(screen.getByTestId('engine-status')).toHaveAttribute('data-state', 'error'),
    )
    const status = screen.getByTestId('engine-status')
    await user.click(within(status).getByRole('button', { name: /Thử lại/ }))
    await waitFor(() => expect(screen.getByTestId('engine-status')).toHaveAttribute('data-state', 'ready'))
    expect(getEngineInfo).toHaveBeenCalledTimes(2)
  })
})
