import { expect, test, type Page } from '@playwright/test'

const E2E_EMAIL = 'e2e@payablesflow.test'
const E2E_PASSWORD = 'e2e-password'
const BACKEND_URL = `http://localhost:${process.env.E2E_BACKEND_PORT ?? '8000'}`

test.beforeEach(async ({ page }) => {
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Network.enable')
  await cdp.send('Network.setCookieControls', {
    enableThirdPartyCookieRestriction: true,
  })
})

async function login(page: Page, email = E2E_EMAIL, password = E2E_PASSWORD) {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
}

async function createInvoice(
  page: Page,
  options: { number: string; amount: string; issueDate: string; dueDate: string; description?: string },
) {
  await page.getByRole('button', { name: 'New invoice' }).first().click()
  await expect(page.getByRole('dialog', { name: 'New invoice' })).toBeVisible()
  await page.getByLabel('Vendor').selectOption({ label: 'Sunrise Traders' })
  await page.getByLabel('Invoice number').fill(options.number)
  await page.getByLabel('Amount (INR)').fill(options.amount)
  await page.getByLabel('Issue date').fill(options.issueDate)
  await page.getByLabel('Due date').fill(options.dueDate)
  if (options.description) {
    await page.getByLabel('Description (optional)').fill(options.description)
  }
  await page.getByRole('button', { name: 'Create invoice' }).click()
  await expect(page).toHaveURL(/\/invoices\/\d+$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(options.number)
}

test('PayablesFlow end-to-end workflow with persisted backend data', async ({ page }) => {
  const pageErrors: string[] = []
  page.on('pageerror', (error) => pageErrors.push(error.message))

  await login(page)
  await expect(page.getByText('No invoices yet').first()).toBeVisible()
  await expect(page.getByText('₹0.00').first()).toBeVisible()

  await page.getByRole('link', { name: 'Vendors', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Vendors', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'New vendor' }).first().click()
  await expect(page.getByRole('dialog', { name: 'New vendor' })).toBeVisible()
  await page.getByLabel('Vendor name').fill('Sunrise Traders')
  await page.getByLabel('Email (optional)').fill('billing@sunrise.test')
  await page.getByLabel('Phone (optional)').fill('+91 98765 43210')
  await page.getByRole('button', { name: 'Create vendor' }).click()
  await expect(page.getByText('Vendor Sunrise Traders created.')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Sunrise Traders' })).toBeVisible()

  await page.getByRole('link', { name: 'Sunrise Traders' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Sunrise Traders')
  await expect(page.getByText('billing@sunrise.test')).toBeVisible()
  await expect(page.getByText('+91 98765 43210')).toBeVisible()
  await expect(page.getByText('No invoices for this vendor')).toBeVisible()

  await page.getByRole('link', { name: 'Invoices', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Invoices', exact: true })).toBeVisible()

  await createInvoice(page, {
    number: 'E2E-1001',
    amount: '25000.50',
    issueDate: '2026-12-01',
    dueDate: '2027-01-15',
    description: 'Monthly supply',
  })
  await expect(page.getByText('Invoice E2E-1001 created as a draft.')).toBeVisible()
  await expect(page.getByTestId('status-draft')).toBeVisible()
  await expect(page.getByText('₹25,000.50').first()).toBeVisible()
  await expect(page.getByText('Monthly supply')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Sunrise Traders' })).toBeVisible()

  await page.getByRole('button', { name: 'Edit invoice' }).click()
  await page.getByLabel('Amount (INR)').fill('30000.75')
  await page.getByLabel('Description').fill('Updated scope')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByText('Invoice updated.')).toBeVisible()
  await expect(page.getByText('₹30,000.75').first()).toBeVisible()
  await expect(page.getByText('Updated scope')).toBeVisible()

  await page.getByRole('button', { name: 'Submit for approval' }).click()
  await expect(page.getByText('Invoice submitted for approval.')).toBeVisible()
  await expect(page.getByTestId('status-pending_approval')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Edit invoice' })).toHaveCount(0)

  await page.getByRole('button', { name: 'Approve invoice' }).click()
  await expect(page.getByText('Invoice approved.')).toBeVisible()
  await expect(page.getByTestId('status-approved')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Mark as paid' })).toBeVisible()

  await page.getByRole('link', { name: 'Back to invoices' }).click()

  await createInvoice(page, {
    number: 'E2E-1002',
    amount: '1200.00',
    issueDate: '2026-01-01',
    dueDate: '2026-01-15',
  })
  await page.getByRole('button', { name: 'Submit for approval' }).click()
  await expect(page.getByTestId('status-pending_approval')).toBeVisible()
  await expect(page.getByText('Overdue', { exact: true })).toBeVisible()

  await page.getByRole('button', { name: 'Reject invoice' }).click()
  await expect(page.getByText('Reject this invoice? This cannot be undone.')).toBeVisible()
  await page.getByRole('button', { name: 'Confirm rejection' }).click()
  await expect(page.getByText('Invoice rejected. This status is final.')).toBeVisible()
  await expect(page.getByTestId('status-rejected')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Approve invoice' })).toHaveCount(0)
  await expect(page.getByText('Overdue', { exact: true })).toHaveCount(0)

  await page.getByRole('link', { name: 'Back to invoices' }).click()

  await createInvoice(page, {
    number: 'E2E-1003',
    amount: '5000.00',
    issueDate: '2026-12-01',
    dueDate: '2027-02-01',
  })
  await page.getByRole('button', { name: 'Submit for approval' }).click()
  await expect(page.getByTestId('status-pending_approval')).toBeVisible()
  await page.getByRole('button', { name: 'Approve invoice' }).click()
  await expect(page.getByTestId('status-approved')).toBeVisible()
  await page.getByRole('button', { name: 'Mark as paid' }).click()
  await expect(page.getByText('Invoice marked as paid. This is a bookkeeping status only; no payment was executed.')).toBeVisible()
  await expect(page.getByTestId('status-paid')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Mark as paid' })).toHaveCount(0)

  await page.getByRole('link', { name: 'Back to invoices' }).click()

  await createInvoice(page, {
    number: 'E2E-1004',
    amount: '750.00',
    issueDate: '2026-01-01',
    dueDate: '2026-01-10',
  })
  await page.getByRole('button', { name: 'Submit for approval' }).click()
  await expect(page.getByTestId('status-pending_approval')).toBeVisible()
  await expect(page.getByText('Overdue', { exact: true })).toBeVisible()

  await page.getByRole('link', { name: 'Invoices', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Invoices', exact: true })).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(4)

  await page.getByLabel('Search invoices').fill('E2E-1002')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('tbody tr')).toContainText('E2E-1002')

  await page.getByLabel('Search invoices').fill('sunrise')
  await expect(page.locator('tbody tr')).toHaveCount(4)

  await page.getByLabel('Search invoices').fill('')
  await page.getByLabel('Status').selectOption('paid')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('tbody tr')).toContainText('E2E-1003')

  await page.getByRole('button', { name: 'Clear filters' }).first().click()
  await expect(page.locator('tbody tr')).toHaveCount(4)

  await page.getByLabel('Overdue only').check()
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('tbody tr')).toContainText('E2E-1004')
  await page.getByLabel('Overdue only').uncheck()
  await expect(page.locator('tbody tr')).toHaveCount(4)

  await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  const statCards = page.locator('.stat-card')
  await expect(statCards.nth(0)).toContainText('Total payables')
  await expect(statCards.nth(0)).toContainText('₹30,750.75')
  await expect(statCards.nth(1)).toContainText('Pending approval')
  await expect(statCards.nth(1)).toContainText('₹750.00')
  await expect(statCards.nth(2)).toContainText('Overdue')
  await expect(statCards.nth(2)).toContainText('₹750.00')
  await expect(statCards.nth(3)).toContainText('Paid')
  await expect(statCards.nth(3)).toContainText('₹5,000.00')
  await expect(page.getByText('Recent invoices')).toBeVisible()
  await expect(page.locator('tbody')).toContainText('E2E-1004')
  await expect(page.locator('.upcoming-list')).toContainText('E2E-1001')
  await expect(page.locator('.upcoming-list')).not.toContainText('E2E-1004')
  await expect(page.locator('.upcoming-list')).not.toContainText('E2E-1003')

  await page.getByRole('link', { name: 'Vendors', exact: true }).click()
  await page.getByRole('link', { name: 'Sunrise Traders' }).click()
  await expect(page.getByText('4 invoices for this vendor')).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(4)
  await expect(page.locator('tbody')).toContainText('E2E-1001')
  await expect(page.locator('tbody')).toContainText('E2E-1002')
  await expect(page.locator('tbody')).toContainText('E2E-1003')
  await expect(page.locator('tbody')).toContainText('E2E-1004')

  expect(pageErrors).toEqual([])
})

test('responsive navigation works on a mobile viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await login(page)

  const toggle = page.getByRole('button', { name: 'Toggle navigation' })
  await expect(toggle).toBeVisible()
  await toggle.click()
  await page.getByRole('link', { name: 'Invoices', exact: true }).click()
  await expect(page).toHaveURL(/\/invoices$/)
  await expect(page.getByRole('heading', { name: 'Invoices', exact: true })).toBeVisible()
  await expect(page.getByText('E2E-1001')).toBeVisible()
})

test('authenticated session persists across reload on the API origin', async ({ page }) => {
  const apiRequests: string[] = []
  page.on('request', (request) => {
    if (new URL(request.url()).pathname.startsWith('/api/')) {
      apiRequests.push(request.url())
    }
  })

  await login(page)
  await expect(page.getByText('Recent invoices')).toBeVisible()
  expect(apiRequests.some((url) => new URL(url).pathname === '/api/summary')).toBe(true)
  expect(apiRequests.some((url) => new URL(url).pathname === '/api/invoices')).toBe(true)
  for (const url of apiRequests) {
    expect(url.startsWith(`${BACKEND_URL}/api/`)).toBe(true)
  }

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toHaveCount(0)
})

test('cross-site login survives third-party cookie restriction', async ({ page, context }) => {
  const protectedStatuses: number[] = []
  page.on('response', (response) => {
    const path = new URL(response.url()).pathname
    if (path.startsWith('/api/') && path !== '/api/auth/me') {
      protectedStatuses.push(response.status())
    }
  })

  await login(page)
  await expect(page.getByText('Recent invoices')).toBeVisible()
  await expect(page.locator('.error-banner')).toHaveCount(0)
  expect(protectedStatuses.length).toBeGreaterThan(0)
  expect(protectedStatuses.every((status) => status === 200)).toBe(true)

  const session = (await context.cookies()).find((cookie) => cookie.name === 'pf_session')
  expect(session?.httpOnly).toBe(true)
  expect(session?.secure).toBe(true)
  expect(session?.sameSite).toBe('None')
  expect(session?.partitionKey).toContain('http://127.0.0.1')
})

test('demo login uses HttpOnly cookie and protects REST endpoints', async ({ page, context }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()

  const anonymous = await page.request.get(`${BACKEND_URL}/api/vendors`)
  expect(anonymous.status()).toBe(401)

  await page.getByLabel('Email').fill(E2E_EMAIL)
  await page.getByLabel('Password').fill('wrong-password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Invalid email or password')).toBeVisible()

  await page.getByLabel('Password').fill(E2E_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()

  const documentCookie = await page.evaluate(() => document.cookie)
  expect(documentCookie).not.toContain('pf_session')
  const cookies = await context.cookies()
  const session = cookies.find((cookie) => cookie.name === 'pf_session')
  expect(session?.httpOnly).toBe(true)
  expect(session?.secure).toBe(true)
  expect(session?.sameSite).toBe('None')
  expect(session?.partitionKey).toContain('http://127.0.0.1')

  const authenticated = await page.request.get(`${BACKEND_URL}/api/vendors`)
  expect(authenticated.status()).toBe(200)

  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  const afterLogout = await page.request.get(`${BACKEND_URL}/api/vendors`)
  expect(afterLogout.status()).toBe(401)

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
})

test('reviewer can create a new account and access an isolated workspace', async ({ page }) => {
  const email = `reviewer-${Date.now()}@example.com`
  const password = 'ReviewerPass123'

  await page.goto('/signup')
  await expect(page.getByRole('heading', { name: 'Create account' })).toBeVisible()
  await expect(page).toHaveURL(/\/signup$/)

  // Client-side validation gives clear feedback before submission.
  await page.getByRole('button', { name: 'Create account', exact: true }).click()
  await expect(page.getByText('Enter your full name (at least 2 characters).')).toBeVisible()
  await expect(page.getByText('Enter your work email.')).toBeVisible()
  await expect(page.getByText('Create a password.')).toBeVisible()

  await page.getByLabel('Full name').fill('Reviewer Person')
  await page.getByLabel('Business name').fill('Reviewer Labs')
  await page.getByLabel('Work email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill('weakpass')
  await page.getByLabel('Confirm password').fill('different')
  await expect(page.getByText('At least 8 characters')).toHaveClass(/requirement-met/)
  await page.getByRole('button', { name: 'Create account', exact: true }).click()
  await expect(page.getByText('Use at least 8 characters with uppercase, lowercase, and a number.')).toBeVisible()
  await expect(page.getByText('Passwords do not match.')).toBeVisible()

  // Password visibility toggle works and stays client-side.
  const passwordInput = page.getByLabel('Password', { exact: true })
  await expect(passwordInput).toHaveAttribute('type', 'password')
  await page.getByRole('button', { name: 'Show', exact: true }).click()
  await expect(passwordInput).toHaveAttribute('type', 'text')
  await page.getByRole('button', { name: 'Hide', exact: true }).click()
  await expect(passwordInput).toHaveAttribute('type', 'password')

  await passwordInput.fill(password)
  await page.getByLabel('Confirm password').fill(password)
  await page.getByRole('button', { name: 'Create account', exact: true }).click()

  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  await expect(page.getByText('Account created. Your workspace is ready.')).toBeVisible()
  await expect(page.getByText('No invoices yet').first()).toBeVisible()
  await expect(page.getByText('₹0.00').first()).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(0)
  await expect(page.getByText('E2E-1001')).toHaveCount(0)

  // Session persists across reloads.
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()

  // New account cannot be duplicated by email.
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Full name').fill('Duplicate Person')
  await page.getByLabel('Business name').fill('Duplicate Labs')
  await page.getByLabel('Work email').fill(email.toUpperCase())
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByLabel('Confirm password').fill(password)
  await page.getByRole('button', { name: 'Create account', exact: true }).click()
  await expect(page.getByText('An account with this email already exists')).toBeVisible()

  // Link back to sign in and use the newly created account.
  await page.getByRole('button', { name: 'Back to sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('wrong-password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Invalid email or password')).toBeVisible()
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  await expect(page.getByText('No invoices yet').first()).toBeVisible()
})
