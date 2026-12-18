# Razorpay Sandbox Setup

QTICK uses the official Razorpay Python SDK and Razorpay Checkout. Only captured,
server-verified payments credit the wallet.

## 1. Install dependencies

Create and activate the project virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell blocks activation, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## 2. Configure test credentials

Copy `.env.example` to `.env`, then enter your Razorpay TEST credentials:

```env
RAZORPAY_KEY_ID=rzp_test_your_key_id
RAZORPAY_KEY_SECRET=your_test_key_secret
RAZORPAY_WEBHOOK_SECRET=
```

The Key Secret and webhook secret must never be committed or exposed to browser
JavaScript.

## 3. Start the application

```powershell
python backend/app.py
```

Open `http://127.0.0.1:5000/login`.

## 4. Test Checkout

1. Sign in and open the passenger dashboard.
2. Select ₹100, ₹500 or ₹1000.
3. Complete a payment using Razorpay's test card or test UPI method.
4. Wait for backend verification.
5. Confirm the wallet balance and transaction history update only after
   verification succeeds.

Use Razorpay's TEST mode payment methods. Do not use real payment credentials
or real funds.

## 5. Optional webhook configuration

Set `RAZORPAY_WEBHOOK_SECRET` and configure this endpoint in the Razorpay
dashboard:

```text
http://your-public-host/api/payment/webhook
```

Subscribe to `payment.captured`. Localhost requires a public HTTPS tunnel for
Razorpay to deliver webhooks.

The webhook and browser verification paths are idempotent: the same Razorpay
payment ID and local order cannot credit the wallet twice.
