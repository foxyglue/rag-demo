import { expect, test, type APIRequestContext, type Page, type Response, type TestInfo } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import type { Assistant, Ask, JobReceipt, Page as ApiPage, Session } from '../src/api/types'

const fixture = (name: string) => fileURLToPath(new URL(`../../tests/fixtures/${name}`, import.meta.url))
const nativeApi = 'http://127.0.0.1:8016'
const documents = '/api/v1/documents'
const sessions = '/api/v1/sessions'
const desktop = { width: 1440, height: 900 }
const mobile = { width: 390, height: 844 }

test.use({ viewport: desktop, reducedMotion: 'reduce' })

function responseFor(page: Page, path: string, method: string) {
  return page.waitForResponse((response) =>
    new URL(response.url()).pathname === path && response.request().method() === method, { timeout: 15_000 })
}

async function finishJob(request: APIRequestContext, response: Response) {
  expect(response.status()).toBe(202)
  const receipt: JobReceipt = await response.json()
  const run = await request.post(`${nativeApi}/__phase6/jobs/${receipt.job_id}`)
  expect(await run.json()).toEqual({ processed: true })
  return receipt
}

async function captureLayouts(page: Page, testInfo: TestInfo, name: 'chat' | 'documents' | 'source') {
  for (const [layout, viewport] of [['desktop', desktop], ['mobile', mobile]] as const) {
    await page.setViewportSize(viewport)
    await page.evaluate(() => document.fonts.ready)
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width)
    if (name === 'chat') {
      const send = await page.getByRole('button', { name: 'Kirim', exact: true }).boundingBox()
      expect(send ? send.y + send.height : Infinity).toBeLessThanOrEqual(viewport.height)
    }
    if (name === 'source' && layout === 'mobile') {
      const panel = await page.getByRole('dialog', { name: 'Sumber dokumen' }).boundingBox()
      expect(panel?.width).toBe(viewport.width)
    }
    await page.screenshot({ path: testInfo.outputPath(`${layout}-${name}.png`), animations: 'disabled' })
  }
  await page.setViewportSize(desktop)
}

async function ask(page: Page, question: string) {
  await page.getByLabel('Pertanyaan').fill(question)
  await page.getByRole('button', { name: 'Kirim', exact: true }).click()
}

test('keyboard, isolasi, versi sumber, stream bertahap, replay dan retry', async ({ page, request }, testInfo) => {
  const pageErrors: string[] = []
  page.on('pageerror', (error) => pageErrors.push(error.message))
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Masuk dengan Google' })).toBeEnabled()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Masuk dengan Google' })).toBeFocused()
  const firstRequest = responseFor(page, sessions, 'GET')
  await page.keyboard.press('Enter')
  expect((await firstRequest).status()).toBe(401)
  await expect(page.getByText('Alice sintetis')).toBeVisible()
  await expect(page.getByText('Belum ada sesi chat.')).toBeVisible()

  const documentsLink = page.getByRole('link', { name: 'Dokumen', exact: true })
  await documentsLink.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
  await expect(documentsLink).toHaveAttribute('aria-current', 'page')
  await expect(page.getByText('Belum ada dokumen.')).toBeVisible()
  await page.getByRole('button', { name: 'Tambah dokumen' }).click()
  await page.getByLabel('File PDF, DOCX, atau PPTX').setInputFiles(fixture('geography.pdf'))

  // The server accepts the first request while the browser loses the response.
  await page.evaluate((path) => {
    const fetchOriginal = window.fetch
    window.fetch = async (input, init) => {
      if (input !== path || init?.method !== 'POST') return fetchOriginal(input, init)
      window.fetch = fetchOriginal
      const accepted = await fetchOriginal(input, init)
      await accepted.body?.cancel()
      throw new TypeError('Synthetic response loss')
    }
  }, documents)
  const originalUpload = responseFor(page, documents, 'POST')
  await page.getByRole('button', { name: 'Unggah dokumen' }).click()
  const accepted = await originalUpload
  expect(accepted.status()).toBe(202)
  const lostKey = accepted.request().headers()['idempotency-key']
  await expect(page.getByRole('alert')).toContainText('Koneksi')
  const replayUpload = responseFor(page, documents, 'POST')
  await page.getByRole('button', { name: 'Ulangi permintaan' }).click()
  const upload = await replayUpload
  expect(lostKey).toBeTruthy()
  expect(upload.request().headers()['idempotency-key']).toBe(lostKey)
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'geography.pdf' }) })
  await expect(card).toHaveCount(1)
  await expect(card.getByText('Dalam antrean')).toBeVisible()
  const original = await finishJob(request, upload)
  await expect(card.getByText('Siap', { exact: true })).toBeVisible()
  const renamePath = `${documents}/${original.document_id}`
  await card.getByRole('button', { name: 'Kelola dokumen' }).click()
  await page.getByRole('menuitem', { name: 'Ubah nama' }).click()
  await card.getByRole('textbox', { name: 'Nama dokumen', exact: true }).fill('Geografi sintetis')
  const renamed = responseFor(page, renamePath, 'PATCH')
  await card.getByRole('button', { name: 'Simpan nama' }).click()
  expect((await renamed).status()).toBe(200)
  await expect(page.getByRole('heading', { name: 'Geografi sintetis' })).toBeVisible()

  await page.getByRole('link', { name: 'Chat' }).click()
  await page.getByLabel('Nama sesi (opsional)').fill('Demo Alice')
  const sessionCreated = responseFor(page, sessions, 'POST')
  await page.getByRole('button', { name: 'Buat sesi' }).click()
  const session: Session = await (await sessionCreated).json()
  const sessionPath = `${sessions}/${session.id}`
  const messagePath = `${sessionPath}/messages`
  const auth = { Authorization: 'Bearer alice' }
  await page.getByText('Semua dokumen', { exact: true }).click()
  await page.getByRole('radio', { name: 'Pilih dokumen (maksimal 20)' }).click()
  await page.getByRole('checkbox', { name: 'Geografi sintetis' }).click()
  const selected = responseFor(page, sessionPath, 'PATCH')
  await page.getByRole('button', { name: 'Simpan pilihan' }).click()
  const patched: Session = await (await selected).json()
  expect(patched.selected_document_ids).toEqual([original.document_id])

  const firstMessage = responseFor(page, messagePath, 'POST')
  await ask(page, 'Apa informasi Jakarta bertahap?')
  const stream = await firstMessage
  expect(stream.headers()['content-type']).toContain('text/event-stream')
  await expect(page.getByTestId('provisional-answer')).toHaveText('Jakarta')
  await expect(page.getByRole('button', { name: /S1.*geography\.pdf/ })).toHaveCount(0)
  expect((await request.post(`${nativeApi}/__phase6/stream/bertahap`)).ok()).toBeTruthy()
  const citation = page.getByRole('button', { name: /S1.*geography\.pdf/ })
  await expect(citation).toBeVisible()
  await expect(citation).toContainText('Halaman 1')
  await captureLayouts(page, testInfo, 'chat')
  await page.setViewportSize(mobile)
  const mobileSessions = page.getByRole('button', { name: 'Sesi chat' })
  await mobileSessions.focus()
  await page.keyboard.press('Enter')
  const sessionSheet = page.getByRole('dialog', { name: 'Sesi chat' })
  await expect(sessionSheet.getByRole('button', { name: 'Demo Alice' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(sessionSheet).toHaveCount(0)
  await expect(mobileSessions).toBeFocused()
  await page.setViewportSize(desktop)
  await expect(page.getByText('Jawaban selesai.', { exact: true })).toHaveCount(1)
  const persisted = await request.post(messagePath, { headers: auth, data: stream.request().postDataJSON() })
  expect(persisted.headers()['content-type']).toContain('application/json')
  const replay: Assistant = await persisted.json()
  expect(replay).toMatchObject({ status: 'complete', content: 'Jakarta [S1]' })
  expect(replay.citations[0]).toMatchObject({ document_id: original.document_id, version_id: original.version_id, page_numbers: [1] })

  await citation.focus()
  await page.keyboard.press('Enter')
  const viewer = page.getByRole('dialog', { name: 'Sumber dokumen' })
  await expect(viewer.getByRole('button', { name: 'Tutup' })).toBeFocused()
  await expect(viewer.getByRole('term').filter({ hasText: 'Halaman' })).toBeVisible()
  await expect(viewer.getByText('1', { exact: true })).toBeVisible()
  await expect(viewer.getByRole('link', { name: 'Unduh sumber' })).toHaveAttribute('href', /^blob:/)
  await captureLayouts(page, testInfo, 'source')
  await page.keyboard.press('Escape')
  await expect(viewer).toHaveCount(0)
  await expect(citation).toBeFocused()

  await page.evaluate((path) => {
    const fetchOriginal = window.fetch
    window.fetch = (input, init) => {
      if (input !== path || init?.method !== 'POST') return fetchOriginal(input, init)
      window.fetch = fetchOriginal
      const connection = new AbortController()
      window.addEventListener('synthetic-network-loss', () => connection.abort(), { once: true })
      const signal = init.signal ? AbortSignal.any([init.signal, connection.signal]) : connection.signal
      return fetchOriginal(input, { ...init, signal })
    }
  }, messagePath)
  const interruptedRequest = responseFor(page, messagePath, 'POST')
  await ask(page, 'Apa informasi Jakarta putus?')
  const interrupted = await interruptedRequest
  const interruptedPayload: Ask = interrupted.request().postDataJSON()
  await expect(page.getByTestId('provisional-answer')).toHaveText('Jakarta')
  await page.evaluate(() => window.dispatchEvent(new Event('synthetic-network-loss')))
  await expect(page.getByRole('alert').filter({ hasText: 'Koneksi terputus' })).toBeVisible()
  await expect(page.getByTestId('provisional-answer')).toHaveCount(0)
  await expect.poll(async () => {
    const history = await request.get(messagePath, { headers: auth })
    const data: ApiPage<Assistant> = await history.json()
    return data.items.find((item) => item.client_request_id === interruptedPayload.client_request_id)?.status
  }).toBe('interrupted')
  const recover = responseFor(page, messagePath, 'POST')
  await page.getByRole('button', { name: 'Periksa permintaan' }).click()
  const recovered = await recover
  expect(recovered.request().postDataJSON()).toEqual(interruptedPayload)
  const failed: Assistant = await recovered.json()
  expect(failed).toMatchObject({ status: 'interrupted', content: null })
  await request.post(`${nativeApi}/__phase6/stream/putus`)
  const retry = responseFor(page, messagePath, 'POST')
  await page.getByRole('button', { name: 'Coba ulang jawaban' }).click()
  const retried = await retry
  expect(retried.request().postDataJSON()).toMatchObject({ content: interruptedPayload.content, retry_of: failed.id })
  expect(retried.request().postDataJSON().client_request_id).not.toBe(interruptedPayload.client_request_id)
  await expect(citation).toHaveCount(2)

  // Use REST to seed sufficiently long history for an opaque-cursor browser check.
  for (let index = 0; index < 9; index++) {
    const response = await request.post(messagePath, {
      headers: auth, data: { content: `Pertanyaan Jakarta ${index} <b>\u0026</b>`, client_request_id: `page-${index}` },
    })
    expect(response.ok()).toBeTruthy()
    expect(await response.text()).toContain('event: done')
  }
  await documentsLink.click()
  const renamedCard = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Geografi sintetis' }) })
  await renamedCard.getByRole('button', { name: 'Kelola dokumen' }).click()
  await page.getByRole('menuitem', { name: 'Ganti file' }).click()
  await renamedCard.getByLabel('File pengganti').setInputFiles(fixture('geography.pptx'))
  const replacing = responseFor(page, `${renamePath}/versions`, 'POST')
  await renamedCard.getByRole('button', { name: 'Unggah versi pengganti' }).click()
  const replacement = await replacing
  await expect(renamedCard.getByText('Dalam antrean')).toBeVisible()
  await expect(renamedCard.getByText(`Versi aktif ${original.version_id}`)).toBeVisible()
  await captureLayouts(page, testInfo, 'documents')
  await renamedCard.getByRole('button', { name: 'Buka versi aktif' }).click()
  await expect(viewer.getByRole('link', { name: 'Unduh sumber' })).toBeVisible()
  await viewer.getByRole('button', { name: 'Tutup' }).click()
  const newVersion = await finishJob(request, replacement)
  expect(newVersion.version_id).not.toBe(original.version_id)
  await expect(renamedCard.getByText(`Versi aktif ${newVersion.version_id}`)).toBeVisible()

  await page.getByRole('link', { name: 'Chat' }).click()
  await page.getByRole('button', { name: 'Demo Alice' }).click()
  await page.getByRole('button', { name: 'Muat pesan berikutnya' }).click()
  const lastQuestion = page.getByText('Pertanyaan Jakarta 8 <b>&</b>', { exact: true })
  await expect(lastQuestion).toBeVisible()
  await expect(lastQuestion.locator('b')).toHaveCount(0)
  await citation.first().click()
  await expect(viewer.getByRole('alert')).toHaveText('Sumber tidak tersedia.')
  await viewer.getByRole('button', { name: 'Tutup' }).click()

  await ask(page, 'Apa informasi tentang Jakarta pada versi kedua?')
  const newCitation = page.getByRole('button', { name: /S1.*geography\.pptx/ })
  await expect(newCitation).toBeVisible()

  // A permanently rejected token must clear Alice's workspace and require login.
  await page.route('**/api/v1/sessions?*', (route) => route.fulfill({
    json: { error: { code: 'INVALID_TOKEN' } }, status: 401,
  }))
  await documentsLink.click()
  await page.getByRole('link', { name: 'Chat' }).click()
  await expect(page.getByRole('alert')).toContainText('Sesi masuk berakhir')
  await expect(page.getByText('Demo Alice')).toHaveCount(0)
  await page.unroute('**/api/v1/sessions?*')
  await page.getByRole('button', { name: 'Masuk dengan Google' }).click()
  await expect(page.getByText('Bob sintetis')).toBeVisible()
  await expect(page.getByText('Belum ada sesi chat.')).toBeVisible()
  await documentsLink.click()
  await expect(page.getByText('Belum ada dokumen.')).toBeVisible()
  const bob = { Authorization: 'Bearer bob' }
  const sourcePath = `${renamePath}/versions/${newVersion.version_id}/source`
  expect((await request.get(sourcePath, { headers: auth })).status()).toBe(200)
  for (const path of [messagePath, renamePath, sourcePath]) {
    expect((await request.get(path, { headers: bob })).status()).toBe(404)
  }
  await page.getByRole('button', { name: 'Keluar' }).click()
  await expect(page.getByRole('button', { name: 'Masuk dengan Google' })).toBeEnabled()
  await expect(page.getByText('Bob sintetis')).toHaveCount(0)
  await page.getByRole('button', { name: 'Masuk dengan Google' }).click()
  await expect(renamedCard).toBeVisible()
  await renamedCard.getByRole('button', { name: 'Kelola dokumen' }).click()
  await page.getByRole('menuitem', { name: 'Hapus dokumen' }).click()
  const deleting = responseFor(page, renamePath, 'DELETE')
  await page.getByRole('alertdialog', { name: 'Hapus dokumen ini?' }).getByRole('button', { name: 'Hapus dokumen' }).click()
  await finishJob(request, await deleting)
  await expect(page.getByText('Belum ada dokumen.')).toBeVisible()
  await page.getByRole('link', { name: 'Chat' }).click()
  await page.getByRole('button', { name: 'Demo Alice' }).click()
  await page.getByRole('button', { name: 'Muat pesan berikutnya' }).click()
  await newCitation.click()
  await expect(viewer.getByRole('alert')).toHaveText('Sumber tidak tersedia.')
  await viewer.getByRole('button', { name: 'Tutup' }).click()

  const deleteSession = page.getByRole('button', { name: 'Hapus sesi', exact: true })
  await deleteSession.click()
  const confirmSession = page.getByRole('alertdialog', { name: 'Hapus sesi ini?' })
  await expect(confirmSession).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(confirmSession).toHaveCount(0)
  await expect(deleteSession).toBeFocused()
  await deleteSession.click()
  const deleted = responseFor(page, sessionPath, 'DELETE')
  await confirmSession.getByRole('button', { name: 'Hapus sesi' }).click()
  expect((await deleted).status()).toBe(204)
  await expect(page.getByText('Belum ada sesi chat.')).toBeVisible()
  expect(pageErrors).toEqual([])
})

test('DOCX dan indeks ulang melalui kontrak dokumen', async ({ page, request }) => {
  await page.goto('/documents')
  await page.getByRole('button', { name: 'Masuk dengan Google' }).click()
  await page.getByRole('button', { name: 'Tambah dokumen' }).click()
  await page.getByLabel('File PDF, DOCX, atau PPTX').setInputFiles(fixture('geography.docx'))
  const upload = responseFor(page, documents, 'POST')
  await page.getByRole('button', { name: 'Unggah dokumen' }).click()
  const original = await finishJob(request, await upload)
  const card = page.getByRole('article').filter({ hasText: 'geography.docx' })
  await expect(card.getByText('Siap', { exact: true })).toBeVisible()
  await card.getByRole('button', { name: 'Kelola dokumen' }).click()
  const path = `${documents}/${original.document_id}`
  const reindex = responseFor(page, `${path}/reindex`, 'POST')
  await page.getByRole('menuitem', { name: 'Indeks ulang' }).click()
  const reindexResponse = await reindex
  expect(reindexResponse.request().headers()['idempotency-key']).toBeTruthy()
  const reindexed = await finishJob(request, reindexResponse)
  expect(reindexed.version_id).not.toBe(original.version_id)
  await expect(card.getByText(`Versi aktif ${reindexed.version_id}`)).toBeVisible()
  await card.getByRole('button', { name: 'Kelola dokumen' }).click()
  await page.getByRole('menuitem', { name: 'Hapus dokumen' }).click()
  const deleting = responseFor(page, path, 'DELETE')
  await page.getByRole('alertdialog', { name: 'Hapus dokumen ini?' }).getByRole('button', { name: 'Hapus dokumen' }).click()
  await finishJob(request, await deleting)
  await expect(card).toHaveCount(0)
})

test('OpenAPI menghasilkan bentuk input chat dan metadata transport yang dipakai klien', async ({ request }) => {
  const response = await request.get(`${nativeApi}/openapi.json`)
  expect(response.ok()).toBeTruthy()
  const { paths } = await response.json()
  const message = paths['/api/v1/sessions/{session_id}/messages']
  const messageSchema = message.post.requestBody.content['application/json'].schema
  const ask = { content: 'Jakarta', client_request_id: 'schema-check', retry_of: 'a'.repeat(32) } satisfies Ask
  expect(Object.keys(messageSchema.properties).sort()).toEqual(Object.keys(ask).sort())
  expect(messageSchema.required).toEqual(['content', 'client_request_id'])
  expect(message.post.responses['200'].content).toHaveProperty('text/event-stream')
  expect(paths['/api/v1/documents'].post.parameters).toEqual(
    expect.arrayContaining([expect.objectContaining({ name: 'Idempotency-Key', in: 'header', required: true })]),
  )
})
