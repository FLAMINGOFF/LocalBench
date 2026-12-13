#!/usr/bin/env perl
# Only needed when changing LocalBench.svg. Requires Inkscape and ImageMagick 7.
# Use PNG-backed ICNS elements for macOS 13+, including the Retina variants.
use strict;
use warnings;
use File::Temp qw(tempdir);
use FindBin qw($Bin);

chdir $Bin or die "Cannot open $Bin: $!";
my $temp = tempdir('render-XXXXXXXX', DIR => $Bin, CLEANUP => 1);
local $ENV{HOME} = $temp;
system('inkscape', 'LocalBench.svg', '--export-width=2048', "--export-filename=$temp/source.png")
    == 0 or die "Cannot rasterize LocalBench.svg";

my %png;
for my $size (16, 32, 64, 128, 256, 512, 1024) {
    my $file = "$temp/$size.png";
    system('magick', "$temp/source.png", '-filter', 'Lanczos', '-resize', "${size}x$size",
           '-strip', '-define', 'png:compression-level=9', "PNG32:$file")
        == 0 or die "Cannot create $file";
    open my $input, '<:raw', $file or die "$file: $!";
    local $/;
    $png{$size} = <$input>;
    my ($width, $height) = unpack('x16NN', $png{$size});
    die "Wrong PNG dimensions" unless $width == $size and $height == $size;
}

my $body = '';
for my $entry (
    [icp4 => 16], [icp5 => 32], [icp6 => 64], [ic07 => 128], [ic08 => 256], [ic09 => 512],
    [ic11 => 32], [ic12 => 64], [ic13 => 256], [ic14 => 512], [ic10 => 1024],
) {
    my ($id, $size) = @$entry;
    $body .= pack('a4N', $id, length($png{$size}) + 8) . $png{$size};
}
open my $out, '>:raw', "$temp/LocalBench.icns" or die "$!";
print {$out} pack('a4N', 'icns', length($body) + 8), $body or die "$!";
close $out or die "$!";
rename "$temp/LocalBench.icns", 'LocalBench.icns' or die "$!";
rename "$temp/256.png", 'LocalBench.png' or die "$!";
