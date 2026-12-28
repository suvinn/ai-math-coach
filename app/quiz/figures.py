"""문제 그림(SVG). 화면이 그림을 HTML로 넣기 때문에, 도형과 글자만 있는 그림인지 확인하고 저장한다."""
from xml.etree import ElementTree

TAGS = {'svg', 'path', 'rect', 'circle', 'ellipse', 'text', 'tspan'}
ATTRIBUTES = {
    'class', 'viewBox', 'role', 'aria-label', 'data-s', 'd', 'x', 'y', 'width', 'height', 'cx', 'cy', 'r', 'rx', 'ry', 'dy',
    'fill', 'fill-opacity', 'stroke', 'stroke-width', 'stroke-linejoin', 'stroke-linecap', 'stroke-dasharray',
    'text-anchor', 'font-size', 'font-style',
}


def check_svg(svg):
    """쓸 수 없는 그림이면 ValueError를 낸다."""
    if '<!' in svg or '<?' in svg:
        raise ValueError('그림에 쓸 수 없는 내용이 있습니다.')
    try:
        root = ElementTree.fromstring(svg)
    except ElementTree.ParseError as e:
        raise ValueError(f'그림을 읽을 수 없습니다: {e}') from e
    if root.tag != 'svg' or 'viewBox' not in root.attrib:
        raise ValueError('viewBox가 있는 svg여야 합니다.')
    for node in root.iter():
        if node.tag not in TAGS:
            raise ValueError(f'그림에 쓸 수 없는 태그: {node.tag}')
        for name, value in node.attrib.items():
            if name not in ATTRIBUTES or 'url(' in value:
                raise ValueError(f'그림에 쓸 수 없는 속성: {name}')
    return svg


def figure_fields(problem):
    return {'figure': problem.figure, 'option_figures': problem.option_figures}
