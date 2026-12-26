import AppKit

func drawIcon() {
    let c = NSGraphicsContext.current!.cgContext
    c.scaleBy(x:1/1024, y:1/1024)
    func fill(_ x: CGFloat,_ y: CGFloat,_ w: CGFloat,_ h: CGFloat,_ r: CGFloat,_ color: NSColor) {
        color.setFill()
        NSBezierPath(roundedRect:NSRect(x:x,y:y,width:w,height:h),xRadius:r,yRadius:r).fill()
    }
    let forest = NSColor(red:0.03,green:0.32,blue:0.23,alpha:1)
    let sea = NSColor(red:0.18,green:0.54,blue:0.44,alpha:1)
    let white = NSColor(red:1,green:0.985,blue:0.925,alpha:1)
    c.saveGState()
    c.setShadow(offset:CGSize(width:0,height:-15),blur:24,color:NSColor.black.withAlphaComponent(0.25).cgColor)
    fill(87,87,850,850,196,forest)
    c.restoreGState()
    let bounds = NSBezierPath(roundedRect:NSRect(x:87,y:87,width:850,height:850),xRadius:196,yRadius:196)
    NSGradient(starting:forest,ending:sea)!.draw(in:bounds,angle:55)
    for i in 0..<3 {
        c.saveGState()
        c.translateBy(x:CGFloat(432 + i*76),y:512)
        c.rotate(by:CGFloat(17 - i*12)*CGFloat.pi/180)
        c.setShadow(offset:CGSize(width:5,height:-12),blur:16,color:NSColor.black.withAlphaComponent(0.24).cgColor)
        fill(-194,-255,388,510,49,[NSColor(red:0.55,green:0.8,blue:0.7,alpha:1),NSColor(red:0.96,green:0.64,blue:0.29,alpha:1),white][i])
        c.setShadow(offset:.zero,blur:0,color:nil)
        if i == 2 {
            fill(-125,75,97,96,23,forest)
            for (j,w) in [240,184,100].enumerated() {
                fill(-125, CGFloat(-20-j*67),CGFloat(w),25,13,forest)
            }
        }
        c.restoreGState()
    }
}
for n in [16,32,128,256,512] {
    for s in [1,2] {
        let w = n*s
        let image = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:w,pixelsHigh:w,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:image)
        NSGraphicsContext.current!.cgContext.scaleBy(x:CGFloat(w),y:CGFloat(w))
        drawIcon()
        NSGraphicsContext.restoreGraphicsState()
        let suffix = s == 2 ? "@2x" : ""
        try image.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:CommandLine.arguments[1]+"/icon_\(n)x\(n)\(suffix).png"))
    }
}
