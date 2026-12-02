// All Staff UI calls to the backend services live here.
//
// The browser only talks to the Split Service. On Azure the Bill Service has
// internal ingress, so staff calls for tables, dishes, stock and bills go to
// the Split Service at /api/staff/bill/..., which passes them on to the Bill
// Service inside Azure. They need the staff login.
//
// Locally the base URL is empty: requests go to the Vite dev server, which
// forwards /api to the Split Service (see vite.config.js). For Azure, set
// VITE_SPLIT_URL at build time to the Split Service's public address.

const SPLIT_URL = import.meta.env.VITE_SPLIT_URL || '';

// Staff login (username and password typed by staff). Kept in memory only,
// never in the code or in browser storage: it is gone when the page reloads.
let staffLogin = null;
export const setStaffLogin = (login) => {
  staffLogin = login;
};
export const getStaffLogin = () => staffLogin;
const basicAuth = (login) => `Basic ${btoa(`${login.username}:${login.password}`)}`;

// Send one request and return the JSON reply.
// Errors from the services look like {"error": "message"}; we throw that
// message so screens can show it. Network failures (service down) get a
// friendly message instead of a raw browser error.
async function request(base, path, { method = 'GET', body, headers = {} } = {}) {
  let response;
  try {
    response = await fetch(base + path, {
      method,
      headers: body === undefined ? headers : { 'Content-Type': 'application/json', ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    const error = new Error('The service is unreachable. Please try again in a moment.');
    error.status = 0;
    throw error;
  }

  if (response.status === 204) return null; // successful delete, no body

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(data?.error || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  // A reply that isn't JSON (for example an HTML page) means the request went to
  // the wrong place. Show an error instead of letting a screen crash on it.
  if (data === null) {
    const error = new Error('The service sent an unexpected reply. Please try again.');
    error.status = 502;
    throw error;
  }
  return data;
}

// Bill Service calls, through the Split Service, with the staff login.
const bill = (path, options = {}) =>
  request(SPLIT_URL, `/api/staff/bill${path}`, {
    ...options,
    headers: {
      'X-EasyPay-Staff': '1',
      ...(staffLogin ? { Authorization: basicAuth(staffLogin) } : {}),
      ...options.headers,
    },
  });
const split = (path, options) => request(SPLIT_URL, path, options);

// ---------- Tables ----------
export const getTables = () => bill('/tables');
export const createTable = (name) => bill('/tables', { method: 'POST', body: { name } });
export const renameTable = (id, name) => bill(`/tables/${id}`, { method: 'PUT', body: { name } });
export const deleteTable = (id) => bill(`/tables/${id}`, { method: 'DELETE' });

// ---------- Dishes (menu) ----------
// dish = { name, price_cents }
export const getDishes = () => bill('/dishes');
export const createDish = (dish) => bill('/dishes', { method: 'POST', body: dish });
export const updateDish = (id, dish) => bill(`/dishes/${id}`, { method: 'PUT', body: dish });
export const deleteDish = (id) => bill(`/dishes/${id}`, { method: 'DELETE' });
// recipe = [{ ingredient_id, amount }]
export const setRecipe = (id, recipe) =>
  bill(`/dishes/${id}/ingredients`, { method: 'PUT', body: recipe });

// ---------- Ingredients (stock) ----------
// ingredient = { name, unit, stock, surplus_level }
export const getIngredients = () => bill('/ingredients');
export const createIngredient = (ingredient) =>
  bill('/ingredients', { method: 'POST', body: ingredient });
export const updateIngredient = (id, ingredient) =>
  bill(`/ingredients/${id}`, { method: 'PUT', body: ingredient });
export const deleteIngredient = (id) => bill(`/ingredients/${id}`, { method: 'DELETE' });

// ---------- Bills ----------
// filters = { status: 'open', table_id: 1 } (both optional)
export const getBills = (filters = {}) => {
  const query = new URLSearchParams(
    Object.entries(filters).filter(([, value]) => value !== undefined && value !== ''),
  ).toString();
  return bill(`/bills${query ? `?${query}` : ''}`);
};
export const getBill = (id) => bill(`/bills/${id}`);
export const createBill = (tableId) => bill('/bills', { method: 'POST', body: { table_id: tableId } });
export const deleteBill = (id) => bill(`/bills/${id}`, { method: 'DELETE' }); // drafts only
export const openBill = (id) => bill(`/bills/${id}/open`, { method: 'POST' });
export const closeBill = (id) => bill(`/bills/${id}/close`, { method: 'POST' });

// ---------- Bill items ----------
export const addItem = (billId, dishId, quantity) =>
  bill(`/bills/${billId}/items`, { method: 'POST', body: { dish_id: dishId, quantity } });
export const updateItem = (billId, itemId, quantity) =>
  bill(`/bills/${billId}/items/${itemId}`, { method: 'PUT', body: { quantity } });
export const deleteItem = (billId, itemId) =>
  bill(`/bills/${billId}/items/${itemId}`, { method: 'DELETE' });

// ---------- Guest menu (surplus dishes first) ----------
// Public, no login needed: the Split Service passes it on to the Bill Service.
export const getMenu = () => split('/api/menu');

// ---------- Payment progress (Split Service, staff only) ----------
// Returns { ready_to_close, needs_review, unallocated_subtotal_cents,
//           allocated_unsettled_subtotal_cents }
// Uses the staff login (HTTP Basic). The username and password are typed by
// staff and only kept in memory, never in the code or in browser storage.
// A wrong login returns 401.
export const getProgress = (billId, login) =>
  split(`/api/staff/bills/${billId}/progress`, {
    headers: { Authorization: basicAuth(login) },
  });

// ---------- Helpers ----------
// 1250 -> "€12.50"
export const formatMoney = (cents) =>
  new Intl.NumberFormat('en-IE', { style: 'currency', currency: 'EUR' }).format(
    (Number(cents) || 0) / 100,
  );
