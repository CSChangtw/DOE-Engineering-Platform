def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def fails(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert set(error) == {"code", "message", "details", "request_id"}
    assert error["code"] == code
    return error
