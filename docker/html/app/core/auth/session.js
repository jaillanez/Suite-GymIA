const TOKEN_KEY = "gymia_token";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
}

export function hasSession() {
  return Boolean(getToken());
}

export function requireSession(redirectPath = "index.html") {
  if (!hasSession()) {
    window.location.href = redirectPath;
    return false;
  }
  return true;
}
