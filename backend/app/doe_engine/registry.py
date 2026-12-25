METHODS = {
    "D01": "full_factorial",
    "D02": "fractional_factorial",
    "D03": "taguchi",
    "D04": "orthogonal_regression",
    "D05": "polynomial_regression",
    "D06": "mixture",
    "D07": "uniform",
    "D08": "rsm",
    "D09": "box_behnken",
    "D10": "central_composite",
}

def list_methods():
    return [{"id": key, "module": value, "status": "planned"} for key, value in METHODS.items()]
