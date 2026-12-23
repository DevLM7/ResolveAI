const signup = location.pathname === '/signup';
const mode = signup ? 'signup' : 'login';
const loginForm = document.querySelector('#login-form');
const signupForm = document.querySelector('#signup-form');
const demo = document.querySelector('#enter-demo');
const form = signup ? signupForm : loginForm;
const submitAccount = form.querySelector('[type="submit"]');
const feedback = form.querySelector('.account-feedback');

document.querySelector('#login-panel').hidden = signup;
document.querySelector('#signup-panel').hidden = !signup;
document.title = signup ? 'ResolveAI · Create an account' : 'ResolveAI · Sign in';

async function enter(action, credentials) {
  if (submitAccount.disabled) return;
  submitAccount.disabled = true;
  demo.disabled = true;
  feedback.textContent = action === 'signup' ? 'Creating account…' : 'Opening workroom…';
  try {
    const response = await fetch(`/api/auth/${action}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(credentials),
    });
    if (response.status === 204) {
      location.replace('/');
      return;
    }
    const error = await response.json().catch(() => ({}));
    feedback.textContent = typeof error.detail === 'string' ? error.detail : 'Try again in a moment.';
  } catch {
    feedback.textContent = 'Could not reach ResolveAI. Try again.';
  }
  submitAccount.disabled = false;
  demo.disabled = false;
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  enter(mode, Object.fromEntries(new FormData(form)));
});
demo.addEventListener('click', () => enter('demo', {}));
