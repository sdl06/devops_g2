import React, { useState } from 'react';
import { getTables, setStaffLogin } from '../api.js';
import Bills from './Bills.jsx';
import Tables from './Tables.jsx';
import Menu from './Menu.jsx';
import Stock from './Stock.jsx';
import GuestMenu from './GuestMenu.jsx';

// Each tab: [label shown on the button, screen component]
const TABS = {
  bills: ['Bills', Bills],
  tables: ['Tables', Tables],
  menu: ['Menu', Menu],
  stock: ['Stock', Stock],
  guestMenu: ['Guest menu', GuestMenu],
};

// Staff sign in first: every staff screen goes through the Split Service, which
// checks the staff login before passing the request on to the Bill Service.
function SignIn({ onSignIn }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    const login = { username, password };
    setBusy(true);
    setError('');
    setStaffLogin(login);
    try {
      await getTables(); // checks the login
      onSignIn(login);
    } catch (e) {
      setStaffLogin(null);
      setError(e.status === 401 ? 'Wrong staff username or password.' : e.message);
    } finally {
      setBusy(false);
      setPassword('');
    }
  }

  return (
    <div className="staff-panel">
      <h2>Staff sign in</h2>
      <p className="staff-hint">Sign in with the staff login to manage tables, the menu and bills.</p>
      {error && <p className="staff-error">{error}</p>}
      <form className="staff-form" onSubmit={handleSubmit}>
        <input
          placeholder="Staff username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          autoComplete="username"
          required
        />
        <input
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          required
        />
        <button type="submit" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </div>
  );
}

export default function StaffApp() {
  const [tab, setTab] = useState('bills');
  const [signedIn, setSignedIn] = useState(false);
  const Screen = TABS[tab][1];

  function signOut() {
    setStaffLogin(null);
    setSignedIn(false);
  }

  return (
    <div className="staff">
      <header className="staff-header">
        <div className="staff-brand">
          Easy<span>Pay</span> <small>Staff</small>
        </div>
        {signedIn && (
          <nav className="staff-tabs">
            {Object.entries(TABS).map(([key, [label]]) => (
              <button
                key={key}
                className={key === tab ? 'active' : ''}
                onClick={() => setTab(key)}
              >
                {label}
              </button>
            ))}
            <button className="secondary" onClick={signOut}>
              Sign out
            </button>
          </nav>
        )}
      </header>
      <main className="staff-main">
        {signedIn ? <Screen /> : <SignIn onSignIn={() => setSignedIn(true)} />}
      </main>
    </div>
  );
}
