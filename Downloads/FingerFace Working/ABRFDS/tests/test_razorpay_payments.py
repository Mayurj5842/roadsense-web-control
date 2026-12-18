import pytest

import app as app_module
import json_db


def set_passenger_session(client, user_id='B1001'):
    with client.session_transaction() as sess:
        sess['user_id'] = user_id


def create_passenger_and_wallet(db, user_id='B1001'):
    db.init_db()
    db.add_user(
        name='Payment Tester',
        email='payment@test.local',
        mobile='9876543210',
        password='test-password',
        fingerprint_id=None,
    )
    user = db.get_user_by_email('payment@test.local')
    user_id = user['id']
    db.create_virtual_wallet(
        user_id,
        'Payment Tester',
        '9876543210',
        'payment@qtick',
        'Test Bank',
        '1234567890',
    )
    return user_id


def test_create_order_requires_authentication(client):
    response = client.post('/api/payment/create-order', json={'amount': 100})
    assert response.status_code == 401


def test_create_order_valid_amount(client, db, monkeypatch):
    user_id = create_passenger_and_wallet(db)
    set_passenger_session(client, user_id)

    monkeypatch.setattr(app_module.payment_service, 'validate_recharge_amount', lambda amount: int(amount))
    monkeypatch.setattr(app_module.payment_service, 'create_payment_order', lambda amount, ref: {
        'key_id': 'rzp_test_placeholder',
        'razorpay_order_id': 'order_test_1',
        'amount': int(amount) * 100,
        'currency': 'INR',
    })

    response = client.post('/api/payment/create-order', json={'amount': 100})
    assert response.status_code == 200
    data = response.get_json()
    assert data['order_id'] == 'order_test_1'
    assert data['amount'] == 10000
    assert db.get_wallet(user_id)['balance'] == 0.0
    assert db.get_payment_order('order_test_1')['user_id'] == user_id


@pytest.mark.parametrize('amount', [0, -100, 150, 1001, 'abc'])
def test_invalid_recharge_amount(client, db, amount):
    user_id = create_passenger_and_wallet(db)
    set_passenger_session(client, user_id)
    response = client.post('/api/payment/create-order', json={'amount': amount})
    assert response.status_code == 400
    assert db.get_wallet(user_id)['balance'] == 0.0


def test_missing_razorpay_configuration(client, db, monkeypatch):
    user_id = create_passenger_and_wallet(db)
    set_passenger_session(client, user_id)

    def missing_config(*args):
        raise app_module.payment_service.PaymentConfigurationError(
            'Razorpay is not configured.'
        )

    monkeypatch.setattr(app_module.payment_service, 'create_payment_order', missing_config)
    response = client.post('/api/payment/create-order', json={'amount': 100})
    assert response.status_code == 503


def test_successful_verification_credits_once(client, db, monkeypatch):
    user_id = create_passenger_and_wallet(db)
    set_passenger_session(client, user_id)

    db.create_payment_order_record({
        'internal_reference': 'QTICK-test',
        'user_id': user_id,
        'razorpay_order_id': 'order_test_2',
        'amount_paise': 10000,
        'amount': 100,
        'currency': 'INR',
        'status': 'CREATED',
        'payment_id': None,
        'signature': None,
        'created_at': '2026-01-01 00:00:00',
    })

    monkeypatch.setattr(app_module.payment_service, 'verify_payment_signature', lambda *args: True)
    monkeypatch.setattr(app_module.payment_service, 'fetch_payment', lambda payment_id: {
        'id': payment_id,
        'order_id': 'order_test_2',
        'amount': 10000,
        'currency': 'INR',
        'status': 'captured',
    })

    payload = {
        'razorpay_order_id': 'order_test_2',
        'razorpay_payment_id': 'pay_test_2',
        'razorpay_signature': 'valid_signature',
    }
    first = client.post('/api/payment/verify', json=payload)
    second = client.post('/api/payment/verify', json=payload)

    assert first.status_code == 200
    assert first.get_json()['success'] is True
    assert second.status_code == 200
    assert second.get_json()['duplicate'] is True
    assert db.get_wallet(user_id)['balance'] == 100.0
    recharge = [
        tx for tx in db.get_transactions(user_id)
        if tx.get('razorpay_payment_id') == 'pay_test_2'
    ]
    assert len(recharge) == 1


def test_invalid_signature_rejected(client, db, monkeypatch):
    user_id = create_passenger_and_wallet(db)
    set_passenger_session(client, user_id)
    db.create_payment_order_record({
        'internal_reference': 'QTICK-test',
        'user_id': user_id,
        'razorpay_order_id': 'order_test_3',
        'amount_paise': 50000,
        'amount': 500,
        'currency': 'INR',
        'status': 'CREATED',
        'payment_id': None,
        'signature': None,
        'created_at': '2026-01-01 00:00:00',
    })
    monkeypatch.setattr(app_module.payment_service, 'verify_payment_signature', lambda *args: False)

    response = client.post('/api/payment/verify', json={
        'razorpay_order_id': 'order_test_3',
        'razorpay_payment_id': 'pay_test_3',
        'razorpay_signature': 'invalid',
    })
    assert response.status_code == 400
    assert db.get_wallet(user_id)['balance'] == 0.0


@pytest.mark.parametrize(
    ('payment', 'expected_message'),
    [
        ({'order_id': 'order_test_4', 'amount': 10001, 'currency': 'INR', 'status': 'captured'}, 'amount mismatch'),
        ({'order_id': 'order_test_4', 'amount': 10000, 'currency': 'USD', 'status': 'captured'}, 'currency mismatch'),
        ({'order_id': 'order_test_4', 'amount': 10000, 'currency': 'INR', 'status': 'authorized'}, 'not been captured'),
    ],
)
def test_payment_validation_rejects_mismatch(client, db, monkeypatch, payment, expected_message):
    user_id = create_passenger_and_wallet(db)
    set_passenger_session(client, user_id)
    db.create_payment_order_record({
        'internal_reference': 'QTICK-test',
        'user_id': user_id,
        'razorpay_order_id': 'order_test_4',
        'amount_paise': 10000,
        'amount': 100,
        'currency': 'INR',
        'status': 'CREATED',
        'payment_id': None,
        'signature': None,
        'created_at': '2026-01-01 00:00:00',
    })
    monkeypatch.setattr(app_module.payment_service, 'verify_payment_signature', lambda *args: True)
    monkeypatch.setattr(app_module.payment_service, 'fetch_payment', lambda payment_id: payment)

    response = client.post('/api/payment/verify', json={
        'razorpay_order_id': 'order_test_4',
        'razorpay_payment_id': 'pay_test_4',
        'razorpay_signature': 'valid_signature',
    })
    assert response.status_code == 400
    assert expected_message in response.get_json()['message'].lower()
    assert db.get_wallet(user_id)['balance'] == 0.0


def test_order_cannot_be_verified_by_another_passenger(client, db, monkeypatch):
    first_id = create_passenger_and_wallet(db)
    db.create_payment_order_record({
        'internal_reference': 'QTICK-test',
        'user_id': first_id,
        'razorpay_order_id': 'order_test_5',
        'amount_paise': 10000,
        'amount': 100,
        'currency': 'INR',
        'status': 'CREATED',
        'payment_id': None,
        'signature': None,
        'created_at': '2026-01-01 00:00:00',
    })
    set_passenger_session(client, 'B9999')

    response = client.post('/api/payment/verify', json={
        'razorpay_order_id': 'order_test_5',
        'razorpay_payment_id': 'pay_test_5',
        'razorpay_signature': 'valid_signature',
    })
    assert response.status_code == 403
