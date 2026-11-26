from django.urls import reverse


def test_password_error_has_one_accessible_target_and_visibility_control(client, db):
    response = client.post(
        reverse("accounts:signup"),
        {
            "email": "person@example.com",
            "password1": "Cedar!River-Route-48",
            "password2": "Different!River-Route-48",
        },
    )
    assert response.status_code == 200
    assert response.content.count(b'id="id_password2_error"') == 1
    assert b'aria-controls="id_password1"' in response.content
    assert b'aria-controls="id_password2"' in response.content
    assert b'minlength="8"' in response.content
    assert b'aria-invalid="true"' in response.content
