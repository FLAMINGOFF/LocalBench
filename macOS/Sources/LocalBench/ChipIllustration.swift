import SwiftUI

/// Orthographic schematic. The decorative traces and die blocks do not represent a measured core count.
struct ChipIllustration: View {
    var body: some View {
        Canvas { context, size in
            let scale = min(size.height / 230, size.width / 295)
            context.translateBy(x: size.width * 0.51, y: size.height * 0.55)
            context.scaleBy(x: scale, y: scale)
            let cyan = Color(red: 0.28, green: 0.97, blue: 0.87)
            let iris = Color(red: 0.48, green: 0.55, blue: 0.99)
            let shadow = Color(red: 0.01, green: 0.09, blue: 0.18)
            let slate = Color(red: 0.13, green: 0.22, blue: 0.31)
            let pearl = Color(red: 0.76, green: 0.94, blue: 0.98)
            let teal = Color(red: 0.04, green: 0.39, blue: 0.44)

            // The board and each layer are projected from the same coordinate system.
            func shape(_ rect: CGRect, _ height: CGFloat, _ radius: CGFloat) -> Path {
                let matrix = CGAffineTransform(a: 0.98, b: 0.39, c: -0.68, d: 0.62, tx: 0, ty: -height)
                return Path(roundedRect: rect, cornerRadius: radius).applying(matrix)
            }

            func plate(_ side: CGFloat, _ height: CGFloat, radius: CGFloat = 9) -> Path {
                shape(CGRect(x: -side / 2, y: -side / 2, width: side, height: side), height, radius)
            }

            func gradient(_ colors: [Color]) -> GraphicsContext.Shading {
                .linearGradient(Gradient(colors: colors), startPoint: CGPoint(x: -110, y: -50), endPoint: CGPoint(x: 100, y: 60))
            }

            let halo = Path(ellipseIn: CGRect(x: -185, y: -125, width: 370, height: 250))
            context.fill(halo, with: .radialGradient(Gradient(colors: [cyan.opacity(0.48), iris.opacity(0.13), .clear]),
                                                     center: .zero, startRadius: 35, endRadius: 156))
            for k in 0..<4 {
                let angle = CGFloat(k) * .pi / 2
                let rotation = CGAffineTransform(rotationAngle: angle)
                let plane = CGAffineTransform(a: 0.98, b: 0.39, c: -0.68, d: 0.62, tx: 0, ty: 4)
                for line in -9...9 {
                    let u = CGFloat(line * 7)
                    let branch = CGFloat(88 + (abs(line) % 4) * 8)
                    let v = u * 1.53
                    let reach = CGFloat(150 + (abs(line) % 3) * 26)
                    var trace = Path()
                    trace.move(to: CGPoint(x: u, y: 68))
                    trace.addLine(to: CGPoint(x: u, y: branch))
                    trace.addLine(to: CGPoint(x: v, y: branch + abs(v - u)))
                    trace.addLine(to: CGPoint(x: v, y: reach))
                    let ink = (line + k).isMultiple(of: 3) ? cyan : iris
                    let path = trace.applying(rotation).applying(plane)
                    context.stroke(path, with: .color(ink.opacity(0.36)), lineWidth: 0.7)
                    let dot = CGRect(x: v - 2.1, y: branch + abs(v - u) - 2.1, width: 4.2, height: 4.2)
                    context.fill(Path(ellipseIn: dot).applying(rotation).applying(plane),
                                 with: .color(ink.opacity(line.isMultiple(of: 2) ? 0.95 : 0.28)))
                }
            }
            context.stroke(plate(178, -6, radius: 15), with: .color(cyan.opacity(0.35)), lineWidth: 0.8)
            context.stroke(plate(168, -6, radius: 12), with: .color(iris.opacity(0.45)), lineWidth: 1.1)
            for depth in -12...1 {
                context.fill(plate(152, CGFloat(depth)), with: gradient([teal, shadow, .black, iris]))
            }
            context.fill(plate(152, 2), with: gradient([teal, shadow, slate]))
            context.stroke(plate(152, 2), with: .color(cyan.opacity(0.78)), lineWidth: 1.3)
            for n in -10...10 {
                let x = CGFloat(n) * 6.4
                for y in [CGFloat(-72), CGFloat(66)] {
                    let horizontal = CGRect(x: x, y: y, width: 2.8, height: 6)
                    let vertical = CGRect(x: y, y: x, width: 6, height: 2.8)
                    for rect in [horizontal, vertical] {
                        context.fill(shape(rect, 3, 0.45), with: .color(pearl.opacity(0.77)))
                    }
                }
            }
            for h in 4...21 {
                context.fill(plate(132, CGFloat(h)), with: gradient([pearl, teal, shadow, slate, iris, pearl]))
            }
            context.fill(plate(132, 22), with: gradient([pearl, teal, iris, pearl]))
            context.fill(plate(128, 23), with: gradient([slate, shadow, slate]))
            context.stroke(plate(128, 23), with: .color(.white.opacity(0.75)), lineWidth: 0.9)
            for i in 0..<4 {
                for j in 0..<4 {
                    if (1...2).contains(i) && (1...2).contains(j) { continue }
                    let x = CGFloat(i) * 29 - 57
                    let y = CGFloat(j) * 29 - 57
                    let rect = CGRect(x: x, y: y, width: 26.5, height: 26.5)
                    let ink = (i + j).isMultiple(of: 3) ? iris : cyan
                    context.fill(shape(rect, 24, 2), with: .color(ink.opacity(0.16)))
                    context.stroke(shape(rect, 24, 2), with: .color(ink.opacity(0.72)), lineWidth: 0.6)
                    for column in 0..<6 {
                        let origin = x + 2.5 + CGFloat(column) * 3.6
                        let strip = CGRect(x: origin, y: y + 3, width: 2, height: 20)
                        context.fill(shape(strip, 24, 0.6), with: .color(ink.opacity(0.5)))
                    }
                }
            }
            context.fill(plate(53, 27, radius: 3), with: gradient([iris, teal, shadow]))
            context.stroke(plate(53, 27, radius: 3), with: .color(pearl), lineWidth: 1)
            var ink = context
            ink.translateBy(x: 0, y: -27)
            ink.rotate(by: .degrees(21.7))
            ink.scaleBy(x: 1, y: 0.85)
            ink.draw(Text("AI").font(.system(size: 29, weight: .bold, design: .rounded)).foregroundColor(.white),
                     at: .zero)
        }
        .accessibilityHidden(true)
    }
}
