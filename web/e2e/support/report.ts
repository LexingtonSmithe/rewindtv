// POST /api/report, answered in the test (Vite doesn't run the Pages Function). Each body is run through the
// function's own field checks (parseReport, shared with functions/api/report.ts), so a report the real function
// would turn away gets its 400 here too, unless a test asks to skip the checks.
import { type Page } from '@playwright/test';
import { parseReport } from '../../src/lib/reports.ts';
import { TOKEN } from './test.ts';

export interface Sent {
  body: Record<string, unknown>;
  /** Why the function's checks would turn it away, or null if they'd pass it. */
  refused: string | null;
}

/**
 * Answers every report with `status` (204: stored) once it passes the checks, and records what was sent.
 * `check: false` answers with `status` whatever was sent.
 */
export async function mockReports(page: Page, status = 204, { check = true } = {}): Promise<Sent[]> {
  const sent: Sent[] = [];
  await page.route('**/api/report', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    const parsed = parseReport(Object.fromEntries(Object.entries(body).filter(([k]) => k !== 'token')));
    const refused = typeof parsed === 'string' ? parsed : body.token === TOKEN ? null : 'no check token';
    sent.push({ body, refused });
    if (check && refused) return route.fulfill({ status: 400, body: refused });
    return route.fulfill({ status, body: '' });
  });
  return sent;
}
