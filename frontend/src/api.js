const BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '');

async function request(path, options = {}) {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    const err = new Error((data && data.error) || `HTTP ${res.status}`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

export function getEventInput(eventId) {
  return request(`/events/${encodeURIComponent(eventId)}/input`);
}

export function putEventInput(eventId, payload) {
  return request(`/events/${encodeURIComponent(eventId)}/input`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function triggerOptimize(eventId, options = {}) {
  return request(`/events/${encodeURIComponent(eventId)}/optimize`, {
    method: 'POST',
    body: JSON.stringify(options),
  });
}

export function triggerRepair(eventId, options = {}) {
  return request(`/events/${encodeURIComponent(eventId)}/repair`, {
    method: 'POST',
    body: JSON.stringify(options),
  });
}

export function getJob(jobId) {
  return request(`/jobs/${encodeURIComponent(jobId)}`);
}

export function getLatestPlan(eventId) {
  return request(`/events/${encodeURIComponent(eventId)}/plans/latest`);
}

export function approvePlan(eventId, planVersion) {
  return request(`/events/${encodeURIComponent(eventId)}/plans/${planVersion}/approve`, {
    method: 'POST',
    body: JSON.stringify({}),
  });
}
